"""Testes de configuracao de empacotamento Android, assets e storage offline."""

from __future__ import annotations

import importlib
import struct
import tomllib
from pathlib import Path

import pytest

import main as app_main
from core import config

_ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"


def _ler_dimensoes_png(caminho: Path) -> tuple[int, int]:
    """Le largura e altura do cabecalho IHDR de um arquivo PNG."""
    cabecalho = caminho.read_bytes()[:24]
    assert cabecalho.startswith(_ASSINATURA_PNG)
    assert cabecalho[12:16] == b"IHDR"
    largura, altura = struct.unpack(">II", cabecalho[16:24])
    return int(largura), int(altura)


class TestPyprojectEmpacotamentoFlet:
    """Valida manifesto pyproject.toml compativel com flet build apk 1.1.4."""

    def test_pyproject_valido_e_metadados_essenciais(self) -> None:
        """Garante parsing via tomllib e presenca das chaves do Flet 1.1.4."""
        caminho_toml = config.DIRETORIO_RAIZ / "pyproject.toml"
        assert caminho_toml.exists()

        dados = tomllib.loads(caminho_toml.read_text(encoding="utf-8"))

        projeto = dados["project"]
        assert projeto["name"] == "p4-market"
        assert projeto["version"] == "1.0.0"
        assert projeto["requires-python"] == ">=3.11"
        assert any(dep.startswith("flet") for dep in projeto["dependencies"])

        tool_flet = dados["tool"]["flet"]
        assert tool_flet["org"] == "com.p4market"
        assert tool_flet["product"] == "P4 Market"
        assert tool_flet["company"] == "P4 Market"
        assert "P4 Market" in tool_flet["copyright"]

        tool_app = tool_flet["app"]
        assert tool_app["path"] == "."
        assert tool_app["module"] == "main"
        for excluido in ("tests", ".venv", "*.db", "exports"):
            assert excluido in tool_app["exclude"]

        tool_splash = tool_flet["splash"]
        assert tool_splash["color"] == "#0D0A14"
        assert tool_splash["dark_color"] == "#0D0A14"
        assert tool_splash["android"] is True

        tool_android = tool_flet["android"]
        assert tool_android["adaptive_icon_background"] == "#0D0A14"


class TestAssetsEGitignore:
    """Valida presenca, assinatura PNG 1024x1024 e visibilidade de assets/."""

    @pytest.mark.parametrize(
        "nome_arquivo",
        ["icon.png", "splash_android.png"],
    )
    def test_assets_png_validos_alta_resolucao(self, nome_arquivo: str) -> None:
        """Verifica assinatura PNG oficial e resolucao quadrada >= 1024px em assets/."""
        caminho = config.DIRETORIO_RAIZ / "assets" / nome_arquivo
        assert caminho.exists()
        largura, altura = _ler_dimensoes_png(caminho)
        assert largura >= 1024
        assert altura >= 1024
        assert largura == altura

    def test_assets_nao_ignorado_no_gitignore_e_configurado_em_main(self) -> None:
        """Confirma que assets/ nao esta bloqueado e main.py referencia assets."""
        gitignore = config.DIRETORIO_RAIZ / ".gitignore"
        linhas = [
            linha.strip()
            for linha in gitignore.read_text(encoding="utf-8").splitlines()
            if linha.strip() and not linha.strip().startswith("#")
        ]
        assert "assets/" not in linhas
        assert "assets" not in linhas
        assert app_main.ASSETS_DIR == "assets"


class TestStorageOfflineAndroid:
    """Simula ambiente Android via FLET_APP_STORAGE_DATA para DB_PATH e exports/."""

    def test_db_path_e_exports_respeitam_flet_app_storage_data(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Resolve banco e subpasta exports/ dentro do storage gravavel do Android."""
        storage_android = tmp_path / "android_app_data"
        monkeypatch.delenv("P4_MARKET_DATA_DIR", raising=False)
        monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(storage_android))

        try:
            config_recarregado = importlib.reload(config)
            esperado_dir = storage_android.resolve()
            assert config_recarregado.DIRETORIO_DADOS == esperado_dir
            assert config_recarregado.DB_PATH == esperado_dir / "p4_market.db"
            assert (
                config_recarregado.obter_caminho_banco()
                == esperado_dir / "p4_market.db"
            )
            assert (
                config_recarregado.obter_diretorio_exports()
                == esperado_dir / "exports"
            )
        finally:
            monkeypatch.delenv("FLET_APP_STORAGE_DATA", raising=False)
            importlib.reload(config)
