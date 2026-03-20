variable "env"              { type = string; default = "staging" }
variable "region"           { type = string; default = "eu-west-2" }
variable "vpc_cidr"         { type = string; default = "10.0.0.0/16" }
variable "k8s_version"      { type = string; default = "1.29" }
variable "node_instance_type" { type = string; default = "m5.xlarge" }
variable "node_desired"     { type = number; default = 3 }
variable "node_min"         { type = number; default = 2 }
variable "node_max"         { type = number; default = 10 }
variable "allowed_cidrs"    { type = list(string); default = ["0.0.0.0/0"] }
variable "db_instance_class" { type = string; default = "db.t3.medium" }
variable "db_password"      { type = string; sensitive = true; default = "change-me-in-prod" }
variable "tags" {
  type    = map(string)
  default = { project = "yapily-banking", managed_by = "terraform" }
}
