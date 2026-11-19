import importlib
import pkgutil
import logging
import app.plugins
from app.plugins.registry import get_registry

logger = logging.getLogger(__name__)


def discover_plugins() -> None:
    skipped = []
    for mod_info in sorted(
        pkgutil.iter_modules(app.plugins.__path__), key=lambda m: m.name
    ):
        if mod_info.name.startswith("_"):
            skipped.append((mod_info.name, "_开头"))
            continue
        module = importlib.import_module(f"app.plugins.{mod_info.name}")
        spec = getattr(module, "PLUGIN", None)
        if spec is None:
            skipped.append((mod_info.name, "无 PLUGIN 声明"))
            continue
        if not isinstance(spec, dict) or not spec.get("name") or not spec.get("runner"):
            skipped.append((mod_info.name, "PLUGIN 声明不完整"))
            continue
        get_registry().register(spec["name"], spec["runner"])
    logger.warning("已跳过 %d 个非插件模块: %s", len(skipped), skipped)
