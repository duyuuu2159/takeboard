> **维护地址已变更。** [查看新版源码和文档](https://github.com/duyuuu2159/opensource-lab/blob/main/kits/takeboard/README.zh-CN.md) · 本仓库保留原有版本与提交记录。

# Takeboard · 现场流程单

[English](README.md) · [节目 CSV](examples/night-ferry.csv) · [离线流程单](examples/night-ferry.html) · [计算规则](docs/timing.md)

**嘉宾最多还能讲多久，才不会挤掉下一次准点连线？**

把播客、小剧场或活动的节目顺序写进 CSV 或 JSON。Takeboard 为每段算出
最晚切出时间，保留间场，超时后只调整未播内容。如果无论如何都赶不上，
它会指出哪个固定时刻会晚几秒，以及最早能在什么时候开始。

Python 3.10+ · 运行时只用标准库 · 离线 · 中英双语打印 · MIT 许可

## 五条命令上手

**免安装**：拿到单文件后，直接运行 `python takeboard.pyz --demo -o desk.html`。
若从源码制作，在根目录运行 `python tools/build_zipapp.py`，输出为 `dist/takeboard.pyz`。
构建和运行都只需要 Python。

**安装命令行工具**：在源码根目录、独立虚拟环境中运行：

```sh
python -m pip install .
takeboard --demo
takeboard --sample -o show.json
takeboard show.json -o initial.html
takeboard show.json --through live=19:48 -o updated.html
```

如已下载 wheel，可离线安装：
`python -m pip install --no-index path/to/takeboard-0.1.0-py3-none-any.whl`。
找不到命令时，把 `takeboard` 换成 `python -m takeboard`。HTML 可以在浏览器
本地打开、打印或另存为 PDF；也可以直接下载[成品示例](examples/night-ferry.html)，不用安装。

## 《夜航电台》现场：多讲 64 秒，仍有 45 秒余量

节目 19:30 开始，19:40 接通船长，19:54 必须播潮汐简报。船长本应在
19:46:56 结束，实际讲到 19:48。软件锁住前面已播段落，把《岸上来信》
从 06:19 缩到 05:15，两次间场都保留，简报仍可准点开播。

| 船长实际结束 | 来信可用时长 | 简报开播 | 退出码 |
|---|---:|---:|---:|
| 19:48:00 | 05:15 | 19:54:00 | 0 |
| **19:48:45** | **04:30** | 19:54:00 | 0 |
| 19:48:46 | 04:30 | 19:54:01 | 1 |

**保点切出 = 19:54 − 30 秒间场 − 04:30 来信最短时长 − 15 秒间场 = 19:48:45。**
这是现场守住下一个固定时刻的极限，不会放宽原定的节目最长时长。

![夜航电台：实录、压缩、保点切出、间场和等待](docs/desk.png)

## 自己写节目

```csv
id,title,duration,min,max,weight,gap,at,owner,notes
intro,开场,01:00,,,,10,,乔,开话筒
talk,访谈,08:30,06:00,09:00,3,20,,梅,优先删末题
spot,合作方口播,00:30,,,,,19:40,乔,按稿播
```

存成 UTF-8 的 `show.csv`。CSV 的开场时刻用 `--start` 指定。
JSON 最简形式为
`{"start":"19:30","cues":[{"id":"a","title":"开场","duration":45}]}`，
顶层可加 `title` 和 `end`。用 `--sample` 导出可编辑的完整 JSON。
命令行 `--title`、`--start`、`--end` 会覆盖同名元数据。

```sh
takeboard show.csv --start 19:30 --end 19:40:30 -o sheet.html
takeboard examples/night-ferry.csv --start 19:30 --end 20:00 -o sheet.csv
takeboard --demo --actual bell=01:20 --actual route=05:10 -f json
takeboard examples/overrun.json -o overnight.html
```

最后一条故意制造跨午夜冲突：午夜钟晚 20 秒，后面仍能在 24:15 收尾。
这时退出码是 **1**，报告仍然可用。

| 字段 | 说明 |
|---|---|
| `id` | 必填，区分大小写，不重复。1–64 个 ASCII 字符，字母或数字开头，可再用点、短横线和下划线。 |
| `title` | 必填，节目名，单行，最多 240 字符。 |
| `duration` | 必填，原定时长，至少 1 秒。 |
| `min`、`max` | 含端点的最短、最长时长。各自缺省为原定时长。两个都不填即定长。 |
| `weight` | 1–10,000 的整数，默认 1；越大越**多承担**压缩或延长，不是保护优先级。 |
| `gap` | 本段**结束后**固定间场，默认 0，不可压缩。末段和跳过的节目也保留。 |
| `at` | 固定开始时刻。首段必须从开场时刻开始，此后各固定时刻和收尾严格递增。 |
| `owner`、`notes` | 可选负责人和提示，分别最多 100 和 1,200 字符，单行。 |

- **时刻**写 `HH:MM[:SS]`。跨午夜显式写 `24:10`，不要写回 `00:10`。
- **时长**写整数秒、`MM:SS` 或 `HH:MM:SS`。因此 `10:20` 作时刻是上午十点二十分，作时长是 620 秒。
- 单个输入时间不超过 999:59:59，文件不超过 8 MiB，最多 10,000 段。支持 UTF-8 BOM。
  CSV 可选空格按缺省处理；JSON 不用的字段直接省略，不接受 null、重复键、未知字段或控制字符。

## 超时怎么改

两种方式每次选一种：

- `--through live=19:48:00`：填写这一段实际结束、尚未开始间场的时刻，之前各段按初排执行。
- `--actual ID=MM:SS`：填写实测时长，可重复，用 0 表示跳过但保留间场。实测值允许超出计划上下限。
  到最后一条实测记录为止，没填的节目锁住**初排时长**，不是原定时长。

每次运行互相独立；如果前面的实测仍然有效，请把它们一起传入。每个固定时刻前
独立分配可用秒数；所有段都延长到上限后若仍有空档，会在最后一次间场后明确标出等待。
时间不足则按最短时长顺延，逐一标出错过的时刻，绝不倒拨时间。
不指定收尾时刻时，最后一个窗口按原定时长安排。

## 输出与集成

现场用 `takeboard --demo --through live=19:49 --lang zh` 查看中文时间表。示例中到潮汐简报还剩 14 分钟，最短需要 14 分 15 秒，因此最早只能在 19:54:15 开始，退出码为 1。节目名和备注保留原文。切换语言不会改动 CSV、HTML 或 JSON 内容。

- `takeboard --help-zh` 显示完整中文参数说明；`takeboard --help` 显示英文帮助。
- 默认输出双语文本。可用 `-f text|html|json|csv`，或通过 `-o` 文件扩展名自动判断。警告写入标准错误。
- **0**：所有固定时刻都守住。**1**：报告已生成，但至少一个时刻失守。**2**：参数、输入或读写错误。
- 目标文件已存在时必须显式使用 `--force`；禁止覆盖输入、其硬链接或符号链接目标。
  新文件默认通过同目录临时文件和独占硬链接发布，请使用支持硬链接的本地文件系统，或把标准输出重定向到新文件。
- CSV 和 JSON 输出是**结果报告，不是输入模板**。CSV 会给类似电子表格公式的文本加前导单引号，
  需要原文请用 JSON。字段及公式参见[算法说明](docs/timing.md)。

## 开发与测试

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip wheel --no-deps . -w dist
```

测试覆盖独立分配算法对照、随机约束、逐秒边界、命令行错误及 HTML 示例一致性。
修改渲染器后用 `takeboard --demo --through live=19:48 -o examples/night-ferry.html --force` 更新示例。

本工具处理单轨有序流程，不负责多舞台资源调度、时钟同步、夏令时转换或逐帧播出。独立舞台请分别排程。
[MIT 许可](LICENSE)
