import os
from typing import Optional


def print_tree(
    start_path: str, prefix: str = "", exclude_dirs: Optional[list[str]] = None
) -> None:
    """In cấu trúc thư mục và file dưới dạng cây, cho phép exclude thư mục"""
    if exclude_dirs is None:
        exclude_dirs = []

    items = sorted(os.listdir(start_path))
    for index, item in enumerate(items):
        path = os.path.join(start_path, item)

        # Skip nếu thư mục nằm trong exclude_dirs
        if os.path.isdir(path) and item in exclude_dirs:
            continue

        connector = "└── " if index == len(items) - 1 else "├── "
        print(prefix + connector + item)

        if os.path.isdir(path):
            extension = "    " if index == len(items) - 1 else "│   "
            print_tree(path, prefix + extension, exclude_dirs)


if __name__ == "__main__":
    root_dir = "F:/02.Projects/AI_AGENTS/DWHAI-erp-integration-microservice/app"  # thay bằng thư mục bạn muốn duyệt, ví dụ: "C:/Users/DONG/Desktop"
    exclude = ["__pycache__", ".git", "venv"]  # danh sách thư mục cần loại bỏ
    print(root_dir)
    print_tree(root_dir, exclude_dirs=exclude)
