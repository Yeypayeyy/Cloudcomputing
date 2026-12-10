# Naskah video demo (target 4 menit)

Siapkan sebelum merekam: lab sudah Start, tab terbuka berurutan (1) README di GitHub, (2) EC2 Instances, (3) Security Group EC2, (4) ECR repository, (5) RDS `supplierdb`, (6) EC2 Instance Connect, (7) terminal laptop. Jangan tampilkan isi `/etc/inventory.env`, `~/.aws/credentials`, atau panel AWS Details lab.

| Waktu | Layar | Yang diucapkan |
|---|---|---|
| 0:00-0:25 | README, diagram arsitektur | "Ini Inventory API, REST API untuk stok barang gudang atau lab. Arsitekturnya: container Docker di EC2, image di ECR, data di RDS MySQL di subnet privat. Klien hanya bisa masuk lewat port 8080." |
| 0:25-0:45 | EC2 Instances, pilih `MonolithicAppServer` | "Ini instance EC2-nya, t2.micro di LabVPC, subnet publik. Di sini container aplikasi berjalan." |
| 0:45-1:00 | Security group EC2, tab Inbound | "Inbound hanya 22 untuk admin, 80 bawaan lab, dan 8080 untuk API." |
| 1:00-1:20 | ECR, repository `inventory-service` | "Image disimpan di ECR privat dengan tag versi v1 dan v2, scan on push aktif. Kalau v2 bermasalah, tinggal jalankan v1 untuk rollback." |
| 1:20-1:45 | RDS `supplierdb`, tab Connectivity | "Data di RDS MySQL. Internet access gateway Disabled, endpoint-nya resolve ke IP privat, jadi database tidak bisa diakses dari internet. Aplikasi memakai database `inventory` dan user khusus yang hanya punya hak ke database itu." |
| 1:45-2:30 | Terminal laptop | Jalankan `curl http://<IP>:8080/health`, `curl http://<IP>:8080/items`, lalu POST tanpa key. "Health menunjukkan database mysql-rds. GET terbuka untuk publik, tapi POST tanpa API key ditolak 401." |
| 2:30-3:05 | Instance Connect | `export $(grep API_KEY /etc/inventory.env)` lalu `./scripts/crud-test.sh http://localhost:8080`. "Dengan API key, create 201, input salah 400, update, delete, dan item yang sudah dihapus 404." |
| 3:05-3:35 | Instance Connect | `docker rm -f inventory-service` lalu `./scripts/deploy.sh v2`, lalu `curl localhost:8080/items`. "Container saya hapus dan saya jalankan ulang dari ECR. Datanya tetap ada karena state hanya disimpan di RDS. Uji reboot EC2 juga pulih sendiri dalam sekitar 98 detik." |
| 3:35-4:10 | README bagian Layanan AWS, atau diagram panel trade-off | Trade-off (lihat di bawah). |
| 4:10-4:25 | README bagian Cleanup | "Setelah demo, `cleanup.sh` menghapus database, user, repository ECR, kredensial, lalu rule 8080 dan lab diakhiri. Terima kasih." |

## Poin trade-off (bagian 3:35)

- **EC2 + Docker, bukan ECS Fargate + ALB.** Lebih sederhana dan murah untuk beban tugas. Kelemahannya, satu EC2 adalah single point of failure. Yang sudah dimitigasi: restart policy dan state di RDS. Langkah berikutnya: ECS dengan 2 task di 2 AZ di belakang ALB.
- **Memakai RDS bawaan lab.** Lab menolak membuat instance RDS baru, jadi saya buat database dan user sendiri di `supplierdb` dengan hak minimal. Karena automated backup instance itu dimatikan, saya buat backup logis dengan `mysqldump` dan sudah diuji restore.
- **API key, bukan Cognito/IAM.** Cukup untuk membedakan baca publik dan tulis terbatas. Kelemahan: HTTP tanpa TLS, jadi key bisa disadap. Langkah berikutnya: HTTPS di ALB dan secret di Secrets Manager, bukan file env.
