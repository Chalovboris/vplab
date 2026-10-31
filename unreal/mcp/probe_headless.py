import json, unreal, os
out = r"G:\Проект_доработки_штатива\UE_LiveLink\Saved\MCP\headless.json"
os.makedirs(os.path.dirname(out), exist_ok=True)
data = {"engine": unreal.SystemLibrary.get_engine_version(),
        "project": unreal.Paths.get_project_file_path(),
        "map": unreal.EditorLevelLibrary.get_editor_world().get_name() if hasattr(unreal, "EditorLevelLibrary") else None}
with open(out, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=1)
print("done")
