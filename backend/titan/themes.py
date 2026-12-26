"""Strict validation of appearance settings (versioned JSON). Tokens themselves are derived in the client
from these few validated choices, so an imported file can never inject arbitrary CSS."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PRESETS = ("neural-nexus", "porcelain", "blueprint", "copper-atelier", "orchid", "field-notes")


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    preset: Literal["neural-nexus", "porcelain", "blueprint", "copper-atelier", "orchid", "field-notes"] = "blueprint"
    mode: Literal["system", "light", "dark"] = "system"
    contrast: Literal["normal", "high"] = "normal"
    density: Literal["compact", "comfortable", "spacious"] = "comfortable"
    motion: Literal["system", "full", "reduced", "off"] = "system"
    fontScale: float = Field(1.0, ge=0.85, le=1.4)
    accent: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
