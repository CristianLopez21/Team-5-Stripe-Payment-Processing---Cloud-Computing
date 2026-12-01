# PostgreSQL para pagos, outbox y ledger (DS-02 + DS-04 en una instancia, ADR-D4-02).
#
# - Emulador: NO se crea nada aquí. Se usa el contenedor `postgres` del docker-compose,
#   porque así el Escenario C puede detenerlo con `docker stop t5-postgres` de forma
#   controlada y las Lambdas lo alcanzan por nombre en la red t5-net.
# - AWS real (use_emulator = false): se crea una instancia RDS mínima en la VPC por defecto.
#   Es pública solo para que las Lambdas (fuera de VPC) la alcancen en el Learner Lab;
#   en producción iría en subredes privadas con RDS Proxy (ver Delivery 3 §5.2).

resource "aws_db_instance" "payments" {
  count = var.use_emulator ? 0 : 1

  identifier          = "t5-payments-db"
  engine              = "postgres"
  engine_version      = "16"
  instance_class      = "db.t3.micro"
  allocated_storage   = 20
  db_name             = var.db_name
  username            = var.db_user
  password            = var.db_password
  publicly_accessible = true
  multi_az            = false # el delta de costo de Multi-AZ se analiza en el informe (sección 08)
  skip_final_snapshot = true
  apply_immediately   = true
}
