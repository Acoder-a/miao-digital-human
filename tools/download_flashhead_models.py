"""只下载喵伴试验所需的 FlashHead Lite 和 Wav2Vec2 文件。"""

from pathlib import Path

from modelscope import snapshot_download


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "models" / "flashhead"


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    targets = (
        (
            "Soul-AILab/SoulX-FlashHead-1_3B",
            DEST / "SoulX-FlashHead-1_3B",
            [
                "Model_Lite/config.json",
                "Model_Lite/diffusion_pytorch_model.safetensors",
                "VAE_LTX/config.json",
                "VAE_LTX/diffusion_pytorch_model.safetensors",
            ],
        ),
        (
            "facebook/wav2vec2-base-960h",
            DEST / "wav2vec2-base-960h",
            [
                "config.json",
                "preprocessor_config.json",
                "model.safetensors",
            ],
        ),
    )
    for repo, local, files in targets:
        print(f"下载 {repo} 到 {local}", flush=True)
        snapshot_download(
            repo,
            local_dir=str(local),
            allow_patterns=files,
            max_workers=4,
        )
        for relative in files:
            path = local / relative
            if not path.is_file() or not path.stat().st_size:
                raise RuntimeError(f"模型文件缺失：{path}")
        print(f"{repo} 就绪", flush=True)


if __name__ == "__main__":
    main()
