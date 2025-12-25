import ast
from pathlib import Path
from typing import List, Optional, Tuple, Union

# Lấy project root = thư mục cha của scripts/
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def extract_defs(filepath: str) -> Tuple[List[str], List[str], List[str]]:
    """
    Extract classes, methods, and functions from a Python file
    Returns: (classes, methods, functions)
    """
    try:
        source = Path(PROJECT_ROOT / filepath).read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception as e:
        print(f"Error reading/parsing file {filepath}: {e}")
        return [], [], []

    classes: List[str] = []
    methods: List[str] = []  # Methods inside classes
    functions: List[str] = []  # Standalone functions

    def format_function_signature(
        node: Union[ast.FunctionDef, ast.AsyncFunctionDef],
        class_name: Optional[str] = None,
    ) -> str:
        """Format function signature with parameters and type hints"""
        params: List[str] = []

        # Handle normal arguments
        for i, arg in enumerate(node.args.args):
            param_str = arg.arg

            # Add type annotation if exists
            if arg.annotation is not None:
                try:
                    param_str += f": {ast.unparse(arg.annotation)}"
                except Exception:
                    param_str += ": Any"

            # Add default value if exists
            defaults_start = len(node.args.args) - len(node.args.defaults)
            if i >= defaults_start:
                default_idx = i - defaults_start
                try:
                    default_value = ast.unparse(node.args.defaults[default_idx])
                    param_str += f" = {default_value}"
                except Exception:
                    param_str += " = ..."

            params.append(param_str)

        # Handle *args
        if node.args.vararg is not None:
            vararg_str = f"*{node.args.vararg.arg}"
            if node.args.vararg.annotation is not None:
                try:
                    vararg_str += f": {ast.unparse(node.args.vararg.annotation)}"
                except Exception:
                    vararg_str += ": Any"
            params.append(vararg_str)

        # Handle keyword-only arguments
        for i, arg in enumerate(node.args.kwonlyargs):
            param_str = arg.arg
            if arg.annotation is not None:
                try:
                    param_str += f": {ast.unparse(arg.annotation)}"
                except Exception:
                    param_str += ": Any"

            # Add default value for kw-only args
            if i < len(node.args.kw_defaults) and node.args.kw_defaults[i] is not None:
                kw_default = node.args.kw_defaults[i]
                if isinstance(kw_default, ast.AST):
                    try:
                        default_value = ast.unparse(kw_default)
                        param_str += f" = {default_value}"
                    except Exception:
                        param_str += " = ..."
                else:
                    param_str += " = ..."

            params.append(param_str)

        # Handle **kwargs
        if node.args.kwarg is not None:
            kwarg_str = f"**{node.args.kwarg.arg}"
            if node.args.kwarg.annotation is not None:
                try:
                    kwarg_str += f": {ast.unparse(node.args.kwarg.annotation)}"
                except Exception:
                    kwarg_str += ": Any"
            params.append(kwarg_str)

        param_str = ", ".join(params)

        # Add return type annotation
        return_annotation = ""
        if node.returns is not None:
            try:
                return_annotation = f" -> {ast.unparse(node.returns)}"
            except Exception:
                return_annotation = " -> Any"

        # Format final signature
        if class_name:
            return f"{class_name}.{node.name}({param_str}){return_annotation}"
        else:
            return f"{node.name}({param_str}){return_annotation}"

    def is_async_function(node: Union[ast.FunctionDef, ast.AsyncFunctionDef]) -> bool:
        """Check if function is async"""
        return isinstance(node, ast.AsyncFunctionDef)

    # Get classes and their methods
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            class_name = node.name

            # Get class inheritance
            bases: List[str] = []
            if node.bases:
                for base in node.bases:
                    try:
                        bases.append(ast.unparse(base))
                    except Exception:
                        bases.append("Unknown")

            inheritance_str = ""
            if bases:
                inheritance_str = f"({', '.join(bases)})"

            classes.append(f"{class_name}{inheritance_str}")

            # Get methods inside the class
            for class_node in node.body:
                if isinstance(class_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    async_prefix = "async " if is_async_function(class_node) else ""
                    method_sig = format_function_signature(class_node, class_name)
                    methods.append(f"{async_prefix}{method_sig}")

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Top-level functions only
            async_prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
            func_sig = format_function_signature(node)
            functions.append(f"{async_prefix}{func_sig}")

    return classes, methods, functions


def export_index(filepath: str, to_markdown: bool = False) -> str:
    """Export class and function index"""
    classes, methods, functions = extract_defs(filepath)

    if to_markdown:
        md_output: List[str] = [f"# Code Index: {filepath}", ""]

        if classes:
            md_output.append("## Classes")
            for c in classes:
                md_output.append(f"- `{c}`")
            md_output.append("")

        if methods:
            md_output.append("## Methods")
            for m in methods:
                md_output.append(f"- `{m}`")
            md_output.append("")

        if functions:
            md_output.append("## Functions")
            for f in functions:
                md_output.append(f"- `{f}`")
            md_output.append("")

        # Summary
        md_output.append("## Summary")
        md_output.append(f"- **Classes**: {len(classes)}")
        md_output.append(f"- **Methods**: {len(methods)}")
        md_output.append(f"- **Functions**: {len(functions)}")
        md_output.append(f"- **Total**: {len(classes) + len(methods) + len(functions)}")

        return "\n".join(md_output)
    else:
        output: List[str] = [f"📁 {filepath}", ""]

        if classes:
            output.append("📌 Classes:")
            for c in classes:
                output.append(f"  - {c}")
            output.append("")

        if methods:
            output.append("🔧 Methods:")
            for m in methods:
                output.append(f"  - {m}")
            output.append("")

        if functions:
            output.append("⚡ Functions:")
            for f in functions:
                output.append(f"  - {f}")
            output.append("")

        output.append(
            f"📊 Total: {len(classes)} classes, {len(methods)} methods, {len(functions)} functions"
        )

        return "\n".join(output)


def export_simple_list(filepath: str) -> str:
    """Export simple list of function/method names only"""
    classes, methods, functions = extract_defs(filepath)

    all_items: List[str] = []

    for class_name in classes:
        clean_name = class_name.split("(")[0]  # Remove inheritance info
        all_items.append(f"class {clean_name}")

    for method in methods:
        # Remove async prefix and return type
        clean_method = method.replace("async ", "").split(" -> ")[0]
        all_items.append(clean_method)

    for function in functions:
        # Remove async prefix and return type
        clean_func = function.replace("async ", "").split(" -> ")[0]
        all_items.append(clean_func)

    return "\n".join(all_items)


if __name__ == "__main__":
    # Ví dụ sử dụng
    file = "app/database/repositories/matching.py"

    print("=== DETAILED INDEX ===")
    print(export_index(file, to_markdown=True))

    print("\n=== SIMPLE LIST ===")
    print(export_simple_list(file))
