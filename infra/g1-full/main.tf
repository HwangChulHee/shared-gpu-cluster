terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source = "hashicorp/aws"
      version = ">= 5.0, < 7.0"
    }
  }
}
provider "aws" {
  region = "ap-northeast-2"
  default_tags {
    tags = {
      Project = "shared-gpu-cluster"
      Environment = "g1-full"
      Session = var.session
      ManagedBy = "Terraform"
    }
  }
}
variable "session" {
  type = string
  validation {
    condition = can(regex("^g1-full-[0-9]{8}T[0-9]{6}Z$", var.session))
    error_message = "Use a unique UTC session ID."
  }
}
variable "revision" {
  type = string
  validation {
    condition = can(regex("^[0-9a-f]{40}$", var.revision))
    error_message = "Use a full Git commit SHA."
  }
}
data "aws_ami" "ubuntu" {
  most_recent = true
  owners = ["099720109477"]
  filter {
    name = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name = "architecture"
    values = ["x86_64"]
  }
}
data "aws_iam_instance_profile" "g1" {
  name = "g1-gpu-ec2-role"
}
resource "aws_vpc" "lab" {
  cidr_block = "10.43.0.0/16"
  enable_dns_support = true
  enable_dns_hostnames = true
}
resource "aws_subnet" "lab" {
  vpc_id = aws_vpc.lab.id
  cidr_block = "10.43.1.0/24"
  availability_zone = "ap-northeast-2a"
  map_public_ip_on_launch = true
}
resource "aws_internet_gateway" "lab" {
  vpc_id = aws_vpc.lab.id
}
resource "aws_route_table" "lab" {
  vpc_id = aws_vpc.lab.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.lab.id
  }
}
resource "aws_route_table_association" "lab" {
  subnet_id = aws_subnet.lab.id
  route_table_id = aws_route_table.lab.id
}
resource "aws_security_group" "lab" {
  name_prefix = "g1-full-"
  vpc_id = aws_vpc.lab.id
  egress {
    from_port = 0
    to_port = 0
    protocol = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_instance" "gpu" {
  ami = data.aws_ami.ubuntu.id
  instance_type = "g6.xlarge"
  subnet_id = aws_subnet.lab.id
  vpc_security_group_ids = [aws_security_group.lab.id]
  associate_public_ip_address = true
  iam_instance_profile = data.aws_iam_instance_profile.g1.name
  instance_initiated_shutdown_behavior = "stop"
  root_block_device {
    volume_type = "gp3"
    volume_size = 100
    encrypted = true
    delete_on_termination = true
  }
  metadata_options {
    http_tokens = "required"
    http_endpoint = "enabled"
    http_put_response_hop_limit = 1
  }
  user_data = templatefile("${path.module}/user-data.sh.tftpl", {
    session = var.session
    revision = var.revision
  })
  tags = { Name = var.session }
  volume_tags = { Name = var.session }
  depends_on = [aws_route_table_association.lab]
}
output "instance_id" {
  value = aws_instance.gpu.id
}
output "ami_id" {
  value = data.aws_ami.ubuntu.id
}
