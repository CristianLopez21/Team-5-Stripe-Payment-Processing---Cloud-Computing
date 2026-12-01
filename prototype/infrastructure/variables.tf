variable "use_emulator" {
  description = "true = despliega en Floci (local). false = despliega en AWS real (AWS Academy Learner Lab)."
  type        = bool
  default     = true
}

variable "region" {
  description = "Región de AWS."
  type        = string
  default     = "us-east-1"
}

variable "emulator_endpoint" {
  description = "Endpoint de Floci visto desde donde corre Terraform."
  type        = string
  default     = "http://localhost:4566"
}

variable "emulator_endpoint_internal" {
  description = "Endpoint de Floci visto desde los contenedores Lambda (red Docker t5-net)."
  type        = string
  default     = "http://floci:4566"
}

variable "build_dir" {
  description = "Carpeta con los zip de las Lambdas generados por scripts/package_lambdas.sh."
  type        = string
  default     = "../build"
}

variable "db_host" {
  description = "Host de PostgreSQL visto desde las Lambdas. En el emulador es el servicio 'postgres' del compose. En AWS real se ignora y se usa el endpoint de RDS."
  type        = string
  default     = "postgres"
}

variable "db_name" {
  type    = string
  default = "payments"
}

variable "db_user" {
  type    = string
  default = "t5app"
}

variable "db_password" {
  description = "Contraseña de la BD. En el emulador coincide con DB_PASSWORD del docker-compose."
  type        = string
  default     = "t5localpass"
  sensitive   = true
}

variable "db_allowed_cidrs" {
  description = "Solo AWS real: CIDRs que pueden conectarse al 5432 de RDS (Lambdas fuera de VPC y psql local)."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "lab_role_arn" {
  description = "ARN de un rol existente para todas las Lambdas (en AWS Academy: el ARN de LabRole, porque el Learner Lab no permite crear roles). Vacío = se crea un rol por función."
  type        = string
  default     = ""
}

variable "webhook_endpoint" {
  description = "URL a la que webhook-worker envía los webhooks."
  type        = string
  default     = "http://webhook-receiver:8080/hook"
}

variable "webhook_secret" {
  type      = string
  default   = "whsec_local"
  sensitive = true
}

variable "bank_timeout_ms" {
  type    = number
  default = 3000
}

variable "bank_latency_ms" {
  type    = number
  default = 50
}

variable "bank_error_rate" {
  type    = number
  default = 0
}

variable "bank_timeout_rate" {
  type    = number
  default = 0
}

variable "outbox_min_age_s" {
  type    = number
  default = 10
}

variable "log_level" {
  type    = string
  default = "INFO"
}
