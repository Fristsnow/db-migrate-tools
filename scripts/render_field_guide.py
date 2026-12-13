"""从 docs/field-config.json 生成 Markdown 阅读版。"""

import json
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "field-config.json"


def literal(value):
    return json.dumps(value, ensure_ascii=False)


def pretty(value, level=0):
    """Keep short objects on one line so a field and its transform stay together."""
    line = literal(value)
    if len(line) + level <= 94 or not isinstance(value, (dict, list)):
        return line
    if isinstance(value, dict):
        lines = [f"{literal(k)}: {pretty(v, level + 2)}" for k, v in value.items()]
    else:
        lines = [pretty(v, level + 2) for v in value]
    pad = "\n" + " " * level
    return line[0] + pad + "  " + ("," + pad + "  ").join(lines) + pad + line[-1]


def block(value):
    return f"```json\n{pretty(value)}\n```"


def table(headers, rows):
    def row(cells):
        return "| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |"

    return "\n".join([row(headers), row(["---"] * len(headers)), *map(row, rows)])


def options(items):
    return table(
        ["配置项", "类型", "必填条件", "省略时", "示例值", "用法"],
        (
            (
                f"`{key}`",
                item["类型"],
                item["必填条件"],
                item["省略时"],
                f"`{literal(item['示例'])}`",
                item["用法"],
            )
            for key, item in items.items()
        ),
    )


def render(book):
    quick = book["快速上手"]
    sections = book["章节"]
    out = [
        f"# {book['标题']}",
        (
            "[JSON 版](field-config.json) · [完整用户任务](#example) · [本地演练](#demo) · "
            "[常见问题](#faq) · [示例文件](#files)"
        ),
        *book["阅读说明"],
        '<a id="index"></a>\n## 按配置位置查阅',
        table(
            ["章节", "配置位置"],
            (
                (f"[{n}. {s['标题']}](#{s['id']})", f"`{s['位置']}`")
                for n, s in enumerate(sections, 1)
            ),
        ),
        '<a id="example"></a>\n## 从自增用户编号迁移到 UUIDv4',
        "\n".join(f"{n}. {step}" for n, step in enumerate(quick["步骤"], 1)),
        "### 完整任务文件",
        f"[{quick['完整任务路径']}](../{quick['完整任务路径']})",
        block(quick["完整任务"]),
        "### 用一条源记录核对结果",
        block(quick["输入样例"]),
        table(["目标列或关联表", "预期结果"], quick["结果说明"].items()),
        '<a id="demo"></a>\n### 本地演练',
        quick["演练说明"],
        "```powershell\n" + "\n".join(quick["命令"]) + "\n```",
        quick["预期结果"],
    ]
    for n, section in enumerate(sections, 1):
        out.extend(
            (
                f'<a id="{section["id"]}"></a>\n## {n}. {section["标题"]}',
                f"`{section['位置']}` · [返回目录](#index)",
                section["说明"],
            )
        )
        if "配置项" in section:
            out.append(options(section["配置项"]))
        for example in section.get("示例", []):
            out.extend((example["说明"], block(example["配置"])))
        if "注意" in section:
            out.append("\n".join(f"- {tip}" for tip in section["注意"]))
        transforms = section.get("转换器", {})
        if transforms:
            out.append(" · ".join(f"[`{k}`](#fn-{k})" for k in transforms))
        for name, transform in transforms.items():
            out.extend(
                (
                    f'<a id="fn-{name}"></a>\n### `{name}`',
                    f"{transform['输入']} → {transform['输出']}。{transform['用法']}",
                    f"示例效果　`{transform['使用效果']}`",
                    block(transform["配置"]),
                )
            )
            if transform["参数"]:
                out.append(options(transform["参数"]))
    out.extend(
        (
            '<a id="faq"></a>\n## 常见问题',
            table(["提示或错误码", "处理方法"], book["常见问题"].items()),
            '<a id="files"></a>\n## 示例文件',
            "\n".join(f"- [{k}](../{v})　`{v}`" for k, v in book["示例文件"].items()),
        )
    )
    return "\n\n".join(out) + "\n"


if __name__ == "__main__":
    content = render(json.loads(DOC.read_text(encoding="utf-8")))
    DOC.with_suffix(".md").write_text(content, encoding="utf-8", newline="\n")
