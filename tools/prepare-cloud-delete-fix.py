"""Create a narrowly scoped candidate for the legacy cloud delete handler."""
import ast
import pathlib
import sys

source_path, output_path = map(pathlib.Path, sys.argv[1:3])
source = source_path.read_text(encoding='utf-8')
tree = ast.parse(source)
functions = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)
             and n.name == 'delete_companion_profile']
if len(functions) != 1:
    raise SystemExit('Expected exactly one deletion handler')
handler = functions[0]
matches = [node for node in handler.body if isinstance(node, ast.If)
           and 'avatar_video_path' in ast.get_source_segment(source, node)
           and 'avatar_runtime.delete' in ast.get_source_segment(source, node)]
if len(matches) != 1:
    raise SystemExit('Expected exactly one legacy inference deletion gate')
gate = matches[0]
lines = source.splitlines(keepends=True)
candidate = ''.join(lines[:gate.lineno - 1] + lines[gate.end_lineno:])
ast.parse(candidate)
output_path.write_text(candidate, encoding='utf-8')
print(f'Prepared candidate; removed {gate.end_lineno - gate.lineno + 1} legacy gate lines')
