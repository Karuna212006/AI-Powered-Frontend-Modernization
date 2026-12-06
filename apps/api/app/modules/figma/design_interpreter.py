import re
from typing import Any

from app.modules.repo_intel.models import Component


def _rgba_to_hex(color: dict[str, Any]) -> str:
    r = max(0, min(255, round(float(color.get("r", 0)) * 255)))
    g = max(0, min(255, round(float(color.get("g", 0)) * 255)))
    b = max(0, min(255, round(float(color.get("b", 0)) * 255)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def interpret_figma_node(
    node_payload: dict[str, Any],
    existing_components: list[Component],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Convert a Figma document/node tree into a structured design specification
    and map design elements to indexed React components with explicit uncertainty reporting.
    """
    colors: set[str] = set()
    typography: list[dict[str, Any]] = []
    spacing: list[dict[str, Any]] = []
    layouts: list[dict[str, Any]] = []
    element_names: list[tuple[str, str, str]] = []

    def walk(node: dict[str, Any]) -> None:
        node_id = str(node.get("id", ""))
        node_name = str(node.get("name", ""))
        node_type = str(node.get("type", ""))
        if node_name and node_type in {"FRAME", "COMPONENT", "INSTANCE", "COMPONENT_SET", "GROUP"}:
            element_names.append((node_id, node_name, node_type))

        for fill in node.get("fills", []) or []:
            if isinstance(fill, dict) and fill.get("visible", True) and fill.get("type") == "SOLID":
                c = fill.get("color")
                if isinstance(c, dict):
                    colors.add(_rgba_to_hex(c))

        if node.get("layoutMode"):
            layouts.append(
                {
                    "node_name": node_name,
                    "layout_mode": node.get("layoutMode"),
                    "primary_axis_align": node.get("primaryAxisAlignItems"),
                    "counter_axis_align": node.get("counterAxisAlignItems"),
                }
            )
            spacing.append(
                {
                    "node_name": node_name,
                    "item_spacing": node.get("itemSpacing", 0),
                    "padding_top": node.get("paddingTop", 0),
                    "padding_right": node.get("paddingRight", 0),
                    "padding_bottom": node.get("paddingBottom", 0),
                    "padding_left": node.get("paddingLeft", 0),
                }
            )

        style = node.get("style")
        if isinstance(style, dict) and style.get("fontFamily"):
            typography.append(
                {
                    "node_name": node_name,
                    "font_family": style.get("fontFamily"),
                    "font_size": style.get("fontSize"),
                    "font_weight": style.get("fontWeight"),
                    "line_height_px": style.get("lineHeightPx"),
                }
            )

        for child in node.get("children", []) or []:
            if isinstance(child, dict):
                walk(child)

    walk(node_payload)

    # Map Figma elements to indexed React components
    comp_by_norm = {_normalize_name(c.name): c for c in existing_components}
    mappings: list[dict[str, Any]] = []
    uncertainties: list[str] = []

    for node_id, node_name, node_type in element_names[:50]:
        norm = _normalize_name(node_name)
        matched = comp_by_norm.get(norm)
        if not matched:
            # Partial substring match as low/medium confidence candidate
            for c_norm, comp in comp_by_norm.items():
                if c_norm and (c_norm in norm or norm in c_norm):
                    matched = comp
                    break

        if matched:
            exact = _normalize_name(matched.name) == norm
            mappings.append(
                {
                    "figma_node_id": node_id,
                    "figma_node_name": node_name,
                    "figma_node_type": node_type,
                    "component_id": str(matched.id),
                    "component_name": matched.name,
                    "file_path": matched.file_path,
                    "confidence": "high" if exact else "medium",
                    "uncertain": not exact,
                }
            )
            if not exact:
                uncertainties.append(
                    f"Figma element '{node_name}' partially matched '{matched.name}'; verify before transformation."
                )
        else:
            mappings.append(
                {
                    "figma_node_id": node_id,
                    "figma_node_name": node_name,
                    "figma_node_type": node_type,
                    "component_id": None,
                    "component_name": None,
                    "file_path": None,
                    "confidence": "unmapped",
                    "uncertain": True,
                }
            )
            uncertainties.append(
                f"Figma element '{node_name}' could not be confidently mapped to an existing component."
            )

    spec = {
        "node_name": node_payload.get("name"),
        "node_type": node_payload.get("type"),
        "colors": sorted(colors),
        "typography": typography[:25],
        "spacing": spacing[:25],
        "layout_properties": layouts[:25],
        "uncertainties": uncertainties[:25],
    }
    return spec, mappings
