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

        before = set(get_registry().list())

        try:
            module = importlib.import_module(f"app.plugins.{mod_info.name}")
        except Exception as exc:
            logger.error("插件 %s 导入失败，已跳过：%s", mod_info.name, exc)
            skipped.append((mod_info.name, "导入失败"))
            continue

        spec = getattr(module, "PLUGIN", None)
        if spec is None:
            skipped.append((mod_info.name, "无 PLUGIN 声明"))
            continue
        if not isinstance(spec, dict) or not spec.get("name") or not spec.get("runner"):
            skipped.append((mod_info.name, "PLUGIN 声明不完整"))
            continue

        try:
            get_registry().register(
                spec["name"], spec["runner"], source=module.__name__
            )
        except Exception as exc:
            logger.error(
                "插件 %s 注册失败（模块 %s），已跳过：%s",
                spec["name"],
                mod_info.name,
                exc,
            )
            skipped.append((f"{mod_info.name}→{spec['name']}", "注册失败"))
            continue

        after = set(get_registry().list())
        unexpected = (after - before) - {spec["name"]}
        if unexpected:
            logger.error(
                "检测到越界注册（%s 在导入期直接写注册表）：%s",
                mod_info.name,
                sorted(unexpected),
            )
            skipped.append((mod_info.name, "越界注册"))

    logger.warning(
        "已跳过 %d 个非插件模块（含非插件与失败项）: %s", len(skipped), skipped
    )
