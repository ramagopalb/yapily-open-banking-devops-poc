variable "project_id"        { type = string }
variable "env"               { type = string; default = "staging" }
variable "region"            { type = string; default = "europe-west2" }
variable "subnet_cidr"       { type = string; default = "10.1.0.0/24" }
variable "pods_cidr"         { type = string; default = "10.2.0.0/16" }
variable "services_cidr"     { type = string; default = "10.3.0.0/20" }
variable "k8s_version"       { type = string; default = "1.29" }
variable "node_machine_type" { type = string; default = "e2-standard-4" }
variable "node_count"        { type = number; default = 2 }
variable "node_min"          { type = number; default = 1 }
variable "node_max"          { type = number; default = 8 }
variable "db_tier"           { type = string; default = "db-g1-small" }
variable "db_password"       { type = string; sensitive = true; default = "change-me-in-prod" }
