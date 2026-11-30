resource "aws_ecr_repository" "yolo" {
  name                 = "${var.name}-yolo"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  image_scanning_configuration {
    scan_on_push = true
  }
}

output "yolo_repository_url" {
  value = aws_ecr_repository.yolo.repository_url
}
