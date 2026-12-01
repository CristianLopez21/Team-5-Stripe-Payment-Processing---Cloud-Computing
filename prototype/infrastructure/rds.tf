# PostgreSQL para pagos, outbox y ledger (DS-02 + DS-04 en una instancia, ADR-D4-02).
#
# - Emulador: NO se crea nada aquí. Se usa el contenedor `postgres` del docker-compose,
#   porque así el Escenario C puede detenerlo con `docker stop t5-postgres` de forma
#   controlada y las Lambdas lo alcanzan por nombre en la red t5-net.
# - AWS real (use_emulator = false): se crea una instancia RDS mínima en la VPC por defecto.
#   Es pública solo para que las Lambdas (fuera de VPC) la alcancen en el Learner Lab;
#   en producción iría en subredes privadas con RDS Proxy (ver Delivery 3 §5.2).

data "aws_vpc" "default" {
  count   = var.use_emulator ? 0 : 1
  default = true
}

# El SG por defecto de la VPC bloquea el tráfico externo: sin esto ni las Lambdas (fuera de VPC)
# ni psql local (apply_schema.sh) llegan al 5432. Abierto a internet solo por ser un prototipo
# temporal del Learner Lab; restringir con var.db_allowed_cidrs si se conoce la IP de origen.
resource "aws_security_group" "db" {
  count = var.use_emulator ? 0 : 1

  name        = "t5-payments-db-sg"
  description = "PostgreSQL del prototipo t5"
  vpc_id      = data.aws_vpc.default[0].id

  ingress {
    description = "PostgreSQL"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = var.db_allowed_cidrs
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_db_instance" "payments" {
  count = var.use_emulator ? 0 : 1

  identifier             = "t5-payments-db"
  engine                 = "postgres"
  engine_version         = "16"
  instance_class         = "db.t3.micro"
  allocated_storage      = 20
  db_name                = var.db_name
  username               = var.db_user
  password               = var.db_password
  publicly_accessible    = true
  vpc_security_group_ids = [aws_security_group.db[0].id]
  multi_az               = false # el delta de costo de Multi-AZ se analiza en el informe (sección 08)
  skip_final_snapshot    = true
  apply_immediately      = true
}
