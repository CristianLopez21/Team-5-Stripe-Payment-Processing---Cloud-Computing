# PostgreSQL for payments, outbox and ledger (DS-02 + DS-04 in one instance, ADR-D4-02).
#
# - Emulator: nothing is created here. The `postgres` container from docker-compose is used,
#   so Scenario C can stop it in a controlled way with `docker stop t5-postgres`
#   and the Lambdas reach it by name on the t5-net network.
# - Real AWS (use_emulator = false): a minimal RDS instance is created in the default VPC.
#   It is public only so the Lambdas (outside the VPC) can reach it in the Learner Lab;
#   in production it would live in private subnets behind RDS Proxy (see Delivery 3 §5.2).

data "aws_vpc" "default" {
  count   = var.use_emulator ? 0 : 1
  default = true
}

# The default VPC SG blocks external traffic: without this, neither the Lambdas (outside the VPC)
# nor local psql (apply_schema.sh) can reach port 5432. Open to the internet only because this is
# a temporary Learner Lab prototype; restrict with var.db_allowed_cidrs if the source IP is known.
resource "aws_security_group" "db" {
  count = var.use_emulator ? 0 : 1

  name        = "t5-payments-db-sg"
  # Kept in Spanish on purpose: changing a security group description forces replacement.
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
  multi_az               = false # the Multi-AZ cost delta is analyzed in the report (section 08)
  skip_final_snapshot    = true
  apply_immediately      = true
}
