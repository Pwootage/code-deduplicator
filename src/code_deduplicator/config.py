"""Configuration for the deduplicator: defaults, TOML file loading, and CLI overrides."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

DEFAULT_EXTENSIONS = (".c", ".h", ".cc", ".cpp", ".hpp", ".cxx", ".hh", ".hxx", ".inl")
DEFAULT_EXCLUDE_GLOBS = ("build/**", ".git/**", "**/*.incl")
DEFAULT_PROMPT_TEMPLATE = (
    "You are naming an extracted C/C++ code snippet for a file named "
    "'<name>.incl'. Reply with ONLY a short descriptive name in "
    "lower_snake_case (2-5 words, no extension, no punctuation other than "
    "underscores) that summarizes what the snippet does. Snippet:\n\n```{code}```"
)


@dataclass(frozen=True, slots=True)
class Config:
    project_root: Path
    ollama_enabled: bool = True
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"
    ollama_timeout: float = 30.0
    ollama_think: bool | None = None
    ollama_prompt_template: str = DEFAULT_PROMPT_TEMPLATE
    min_lines: int = 4
    extensions: tuple[str, ...] = DEFAULT_EXTENSIONS
    exclude_globs: tuple[str, ...] = DEFAULT_EXCLUDE_GLOBS
    output_dir: str = "incl"
    max_passes: int = 25
    manifest_path: str = ".dedup-manifest.json"

    @classmethod
    def load(cls, project_root: Path, config_file: Path | None = None) -> "Config":
        overrides: dict = {}
        if config_file is not None:
            with open(config_file, "rb") as fh:
                overrides = tomllib.load(fh)
        return cls.from_mapping(project_root, overrides)

    @classmethod
    def from_mapping(cls, project_root: Path, overrides: dict) -> "Config":
        known = {f.name for f in fields(cls)} - {"project_root"}
        kwargs = {k: v for k, v in overrides.items() if k in known}
        for key in ("extensions", "exclude_globs"):
            if key in kwargs:
                kwargs[key] = tuple(kwargs[key])
        return cls(project_root=project_root, **kwargs)
