# Bukti pengujian

Semua uji dijalankan pada deployment asli di AWS Academy, 10 Desember 2026 (UTC): EC2 `MonolithicAppServer` (44.222.94.10), image `inventory-service:v2` dari ECR, data di RDS MySQL `supplierdb`. Log lengkap ada di [evidence/logs](../evidence/logs), screenshot di [evidence](../evidence).

## Ringkasan

| # | Uji | Cara | Hasil yang diharapkan | Hasil | Bukti |
|---|---|---|---|---|---|
| 1 | CRUD lengkap | `scripts/crud-test.sh` di EC2 | 201, 200, 400, 404 sesuai skenario | Lulus | [01-crud.log](../evidence/logs/01-crud.log) |
| 2 | Akses dari internet | curl dari laptop ke port 8080 | GET 200, tulis tanpa key 401 | Lulus | [02-external-security.log](../evidence/logs/02-external-security.log), [14-security-test.jpg](../evidence/14-security-test.jpg) |
| 3 | Persistensi data | hapus container dan volume, jalankan container baru dari ECR | Data tetap ada | Lulus, 2 item tetap ada | [03-persistence.log](../evidence/logs/03-persistence.log), [13-persistence-test.jpg](../evidence/13-persistence-test.jpg) |
| 4 | Keamanan di server | cek user container, izin file secret, input jahat, secret di repo | Semua ditolak / aman | Lulus | [04-server-security.log](../evidence/logs/04-server-security.log) |
| 5 | Kegagalan aplikasi (F1) | `kill -9` proses container | Container restart otomatis | Pulih sekitar 6 detik | [05-failure-recovery.log](../evidence/logs/05-failure-recovery.log), [15-failure-recovery.jpg](../evidence/15-failure-recovery.jpg) |
| 6 | Database putus (F2) | blok port 3306 dengan iptables | Health 503, pulih saat koneksi kembali | Lulus (lihat catatan) | [05-failure-recovery.log](../evidence/logs/05-failure-recovery.log) |
| 7 | EC2 reboot (F3) | `sudo reboot` | API kembali tanpa campur tangan | Pulih dalam 98 detik, data utuh | [06-reboot.log](../evidence/logs/06-reboot.log) |
| 8 | Data terhapus (F4) | backup `mysqldump`, hapus semua item, restore | 3 item kembali | Lulus | [07-backup-restore.log](../evidence/logs/07-backup-restore.log), [19](../evidence/19-backup-delete.jpg), [20](../evidence/20-restore-ok.png) |
| 9 | Tes otomatis | `python inventory-service/test_app.py` | `OK` | Lulus | dijalankan lokal (SQLite) |

## 1. Fungsionalitas (CRUD)

Skrip [scripts/crud-test.sh](../scripts/crud-test.sh) menjalankan berurutan: health, POST tanpa key (401), POST valid (201), POST tidak valid (400), GET daftar, GET satu, PUT quantity menjadi 7, DELETE, lalu GET item yang sudah dihapus (404). Health menunjukkan `"database": "mysql-rds"`, artinya data benar-benar ditulis ke RDS.

## 2. Persistensi data

1. Dua item dibuat: `PRJ-EPS-051` dan `CBL-HDMI-2M`.
2. `docker rm -f inventory-service` dan `docker volume rm inventory-data`, jadi tidak ada data lokal yang tersisa.
3. Container baru dijalankan dari image ECR `v2`. Hostname container berubah (9caa5b2d6b04 menjadi 3cad11693c9d).
4. `GET /items` tetap mengembalikan 2 item yang sama.

Uji reboot (F3) juga membuktikan hal yang sama di level instance: setelah EC2 restart, data tetap ada.

## 3. Uji keamanan

| Kontrol | Uji | Hasil |
|---|---|---|
| API key untuk operasi tulis | POST/DELETE tanpa key dan dengan key salah dari internet | 401 |
| Query berparameter | `GET /items/' OR '1'='1` | 404, tidak ada kebocoran data |
| Validasi input | `quantity: -5` dan `quantity: "10"` | 400 |
| SKU unik | POST SKU yang sudah ada | 409 |
| Batas ukuran body | body 20 KB | 413 |
| Container non-root | `docker exec ... id` | `uid=999(app)` |
| File secret | `ls -l /etc/inventory.env` | `-rw-------` (hanya owner) |
| RDS tidak publik | `nslookup` endpoint dari laptop, buka TCP 3306 dari internet | IP privat 10.16.40.130, koneksi timeout |
| Tidak ada secret di repo | `git grep` pola access key, secret, password | Tidak ditemukan |
| Least privilege DB | user `inventory_app` mencoba `FLUSH TABLES` dan `SET GTID` saat backup | Ditolak (hanya punya hak ke `inventory.*`) |

Console: [17-rds-not-public.jpg](../evidence/17-rds-not-public.jpg) (Internet access gateway: Disabled), [18-ec2-sg-inbound-8080.jpg](../evidence/18-ec2-sg-inbound-8080.jpg), [16-ecr-image-v2.jpg](../evidence/16-ecr-image-v2.jpg).

Temuan yang dicatat sebagai risiko: API masih HTTP tanpa TLS, `DBSecurityGroup` bawaan lab mengizinkan 3306 dari `0.0.0.0/0` (ditahan oleh subnet privat), enkripsi storage dan automated backup `supplierdb` dimatikan oleh lab.

## 4. Kegagalan dan pemulihan

| Skenario | Yang terjadi | Mekanisme pemulihan | Waktu pulih |
|---|---|---|---|
| F1 proses app mati | API tidak menjawab (HTTP 000) | Docker `--restart unless-stopped`, RestartCount 0 menjadi 1 | sekitar 6 detik |
| F2 RDS tidak terjangkau | `/health` 503 `degraded` dengan error `OperationalError` | Koneksi dibuka per request, jadi begitu jaringan kembali API langsung sehat tanpa restart | langsung setelah koneksi pulih |
| F3 EC2 reboot | API down sejak t+3 detik | Service docker aktif saat boot dan restart policy menyalakan container | 98 detik |
| F4 data terhapus | Semua item hilang (count 0) | Restore dari `mysqldump` (`scripts/db-backup.sh`) | kurang dari 1 menit |

Catatan F2: pada saat uji, `GET /items` membalas HTML 500 ketika DB putus. Ini diperbaiki di `app.py` dengan error handler yang membalas JSON 503 `"Database unavailable, please retry"`, dan dicek otomatis di `test_app.py`.

Catatan F4: restore pertama gagal karena file dump berisi perintah `SET @@GLOBAL.GTID_PURGED` yang butuh hak SUPER, dan user aplikasi memang tidak diberi hak itu. Restore kedua memakai baris `INSERT` saja dan berhasil. `scripts/db-backup.sh` kini memakai `--set-gtid-purged=OFF` agar file backup langsung bisa di-restore.
