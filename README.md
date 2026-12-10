# Inventory API di AWS (Cloud Computing, proyek akhir)

REST API untuk mencatat stok barang di gudang atau lab: tambah barang, lihat daftar, ubah jumlah dan lokasi, hapus data. Aplikasi berjalan sebagai container Docker di Amazon EC2, image disimpan di Amazon ECR, dan data disimpan di Amazon RDS for MySQL. Semua dibangun di AWS Academy Lab "Microservices and CI/CD Pipeline Builder" (region `us-east-1`).

Dokumen ini menjelaskan arsitektur akhir (as-built), layanan AWS yang dipakai, endpoint API, langkah deployment dan cleanup. Bukti pengujian ada di [docs/testing.md](docs/testing.md).

## Arsitektur akhir (as-built)

![Arsitektur as-built](docs/architecture-diagram.png)

Alur singkat:

1. Kode di-pull ke EC2, `scripts/deploy.sh` membangun image Docker dan mendorongnya ke Amazon ECR (tag `v2`).
2. Container dijalankan dari image ECR dengan `--restart unless-stopped` dan `--env-file /etc/inventory.env`.
3. Klien memanggil API lewat port 8080. Aplikasi mengecek API key dan memvalidasi input, lalu membaca/menulis ke RDS MySQL lewat jaringan privat VPC (port 3306).
4. Container tidak menyimpan state. Seluruh data ada di RDS, jadi container atau EC2 bisa diganti tanpa kehilangan data (lihat uji persistensi).

## Layanan AWS yang digunakan

| Layanan | Resource | Fungsi | Alasan dipilih (trade-off) |
|---|---|---|---|
| Amazon EC2 | `MonolithicAppServer` (t2.micro, Ubuntu 20.04, Docker) | Menjalankan container API | Sudah tersedia di lab dan murah. Kekurangannya: satu instance berarti single point of failure (dimitigasi restart policy, dibahas di bawah) |
| Amazon ECR | Repository privat `inventory-service` (`v1`, `v2`) | Menyimpan image Docker berversi | Registry terkelola di akun yang sama, akses diatur IAM, scan on push, tag versi memudahkan rollback |
| Amazon RDS for MySQL | `supplierdb` (MySQL 8.4, db.t3.micro, Single-AZ), database `inventory` | Penyimpanan data persisten | Database terkelola, tidak publik, terpisah dari siklus hidup container. Lab menolak `rds:CreateDBInstance`, jadi dipakai RDS bawaan lab dengan database dan user sendiri |
| Amazon VPC | `LabVPC` 10.16.0.0/16, subnet publik (EC2) dan privat (RDS) | Isolasi jaringan | RDS hanya punya IP privat (10.16.40.130), tidak bisa dijangkau dari internet |
| Security Group | `Ec2AppNodeSecurityGroup` (22, 80, 8080), `DBSecurityGroup` (3306) | Firewall per resource | Port 8080 dibuka untuk API, database tidak punya akses internet |
| AWS IAM / STS | Kredensial sesi `voclabs` | Login dan push/pull ECR | Kredensial sementara, hanya ada di server selama deploy, dihapus saat cleanup |
| EC2 Instance Connect | | Akses shell admin | Tanpa key pair permanen |

Yang tidak dipakai dan alasannya:
- **ECS Fargate + ALB**: lebih tahan gangguan (beberapa task di beberapa AZ), tapi lebih mahal dan lebih banyak bagian. Untuk beban tugas ini, 1 EC2 dengan restart policy sudah cukup. Ini langkah lanjutan yang paling bernilai.
- **RDS Multi-AZ / instance RDS sendiri**: diblokir lab dan menambah biaya. Sebagai gantinya ada backup logis `scripts/db-backup.sh`, karena automated backup `supplierdb` dimatikan oleh lab.
- **Secrets Manager**: lebih aman dari file env, tapi menambah ketergantungan IAM yang tidak tersedia di lab. Secret disimpan di `/etc/inventory.env` (mode 600) di server, tidak pernah masuk repo.

## Entitas: Item

| Field | Tipe | Keterangan |
|---|---|---|
| `itemId` | string (UUID) | Primary key, dibuat otomatis |
| `name` | string | Wajib |
| `sku` | string | Wajib, unik |
| `category` | string | Opsional |
| `quantity` | integer >= 0 | Wajib |
| `location` | string | Opsional, lokasi rak/gudang |
| `createdAt`, `updatedAt` | ISO 8601 | Diisi otomatis |

## Endpoint API

Base URL saat pengujian: `http://44.222.94.10:8080` (sudah dimatikan setelah cleanup).

| Method | Path | Auth | Respons |
|---|---|---|---|
| `GET` | `/health` | - | 200 `{status: ok, database: mysql-rds}`, 503 `degraded` jika DB tidak terjangkau |
| `GET` | `/items` | - | 200 `{count, items}` |
| `GET` | `/items/{itemId}` | - | 200 item, 404 |
| `POST` | `/items` | `X-API-Key` | 201 item baru, 400 data tidak valid, 401 tanpa/salah key, 409 SKU duplikat, 413 body > 16 KB |
| `PUT` | `/items/{itemId}` | `X-API-Key` | 200 item terbaru, 400, 401, 404, 409 |
| `DELETE` | `/items/{itemId}` | `X-API-Key` | 200 pesan konfirmasi, 401, 404 |

Semua endpoint membalas 503 `{"message": "Database unavailable, please retry"}` jika RDS tidak bisa dihubungi.

Contoh:

```bash
curl http://<EC2_PUBLIC_IP>:8080/items
curl -X POST http://<EC2_PUBLIC_IP>:8080/items \
  -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
  -d '{"name":"Kabel HDMI 2m","sku":"CBL-HDMI-2M","category":"Aksesoris","quantity":25,"location":"Gudang A - Rak 4"}'
```

## Struktur repo dan dependensi

```
inventory-service/   app.py (Flask), Dockerfile, requirements.txt, test_app.py
scripts/             deploy.sh, setup-db.sh, db-backup.sh, crud-test.sh, cleanup.sh
docs/                diagram arsitektur, bukti pengujian, design brief minggu 12
evidence/            screenshot AWS dan log uji (evidence/logs/)
```

Dependensi (`inventory-service/requirements.txt`): Flask 3.1, gunicorn 23, PyMySQL 1.1 (extra `rsa` untuk autentikasi `caching_sha2_password` MySQL 8). Image dasar `python:3.12-slim`, container berjalan sebagai user non-root `app`.

## Menjalankan lokal

Tanpa `DATABASE_URL`, aplikasi memakai SQLite di `/data/inventory.db`, cukup untuk pengembangan dan tes.

```bash
pip install -r inventory-service/requirements.txt
python inventory-service/test_app.py        # tes otomatis, mencetak OK

cd inventory-service
docker build -t inventory-service:dev .
docker run -d -p 8080:5000 -e API_KEY=dev-key -v inventory-data:/data inventory-service:dev
API_KEY=dev-key ../scripts/crud-test.sh http://localhost:8080
```

## Deployment ke AWS

Prasyarat: lab sudah di-start, EC2 `MonolithicAppServer` berjalan, RDS `supplierdb` tersedia.

1. **Security group.** Di `Ec2AppNodeSecurityGroup`, tambah inbound Custom TCP 8080 dari `0.0.0.0/0` (hanya GET yang publik, operasi tulis wajib API key).
2. **Masuk ke EC2** lewat EC2 Instance Connect (user `ubuntu`), lalu ambil kode:
   ```bash
   git clone https://github.com/Yeypayeyy/Cloudcomputing.git && cd Cloudcomputing   # atau: git pull
   ```
3. **Siapkan database** (sekali saja). Skrip membuat database `inventory`, user `inventory_app` dengan password acak dan hak hanya ke `inventory.*`, lalu menulis `DATABASE_URL` dan `API_KEY` acak ke `/etc/inventory.env` (mode 600):
   ```bash
   DB_HOST=<endpoint RDS> ADMIN_USER=<user MySQL yang boleh CREATE USER> ./scripts/setup-db.sh
   ```
4. **Kredensial AWS sementara.** Salin isi *AWS Details → AWS CLI* dari panel lab ke `~/.aws/credentials`, cek dengan `aws sts get-caller-identity`.
5. **Build, push, dan jalankan:**
   ```bash
   ./scripts/deploy.sh v2
   ```
   Skrip membuat repository ECR jika belum ada (scan on push aktif), build image, push ke ECR, lalu menjalankan ulang container dari image ECR dan mencetak hasil `/health`.
6. **Uji:**
   ```bash
   export $(grep API_KEY /etc/inventory.env)
   ./scripts/crud-test.sh http://localhost:8080
   ```

Rollback: jalankan container dari tag lama, misalnya `docker run ... <registry>/inventory-service:v1`.

## Cleanup

Dilakukan setelah bukti pengujian dan video selesai, supaya tidak ada resource berbayar yang tertinggal.

```bash
DB_HOST=<endpoint RDS> ADMIN_USER=<admin MySQL> ./scripts/cleanup.sh
```

Skrip menghapus container, volume, dan image lokal, `DROP DATABASE inventory` dan `DROP USER inventory_app`, file `/etc/inventory.env`, backup dan log di server, repository ECR beserta semua image, lalu kredensial AWS di `~/.aws/credentials`. Setelah itu di console:

1. Hapus inbound rule 8080 dari `Ec2AppNodeSecurityGroup`.
2. Hapus security group `inventory-db-sg` (dibuat saat mencoba membuat RDS sendiri, tidak terpakai).
3. Tekan **End Lab** di AWS Academy agar EC2 dan RDS lab berhenti.

RDS `supplierdb` dan EC2 `MonolithicAppServer` adalah resource bawaan lab, jadi tidak dihapus manual. Keduanya berhenti saat lab diakhiri.

## Keamanan

- Tidak ada access key, secret key, atau password di repo. Dicek dengan `git grep` (lihat [docs/testing.md](docs/testing.md#3-uji-keamanan)).
- `DATABASE_URL` dan `API_KEY` hanya ada di `/etc/inventory.env` di server (mode 600), dibuat acak oleh `setup-db.sh`.
- User database `inventory_app` hanya punya hak `SELECT, INSERT, UPDATE, DELETE, CREATE` pada database `inventory`.
- RDS tidak punya akses internet. Endpoint-nya resolve ke IP privat dan koneksi dari luar AWS gagal.
- Operasi tulis wajib header `X-API-Key` (dibandingkan dengan `hmac.compare_digest`), query SQL selalu berparameter, input divalidasi, body dibatasi 16 KB.
- Container berjalan sebagai user non-root, image di ECR privat dengan scan on push.
- Batasan yang diketahui: API masih HTTP (belum HTTPS), dan `DBSecurityGroup` bawaan lab mengizinkan 3306 dari `0.0.0.0/0`. Risikonya ditahan oleh subnet privat tanpa IP publik, dan perbaikannya adalah membatasi sumber ke SG EC2.

## Riwayat

Minggu 12: rancangan awal dan deploy pertama (EC2 + ECR + SQLite di Docker volume), lihat [docs/deployment-plan.md](docs/deployment-plan.md) dan [docs/design-brief.pdf](docs/design-brief.pdf). Proyek akhir: data dipindah ke RDS MySQL, ditambah API key, health check yang mengecek DB, skrip deploy/setup/backup/cleanup, serta pengujian persistensi, keamanan, dan pemulihan.
