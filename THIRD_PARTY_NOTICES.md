# 第三方说明

- **lunar-python 1.4.8**：MIT，作者 6tail。通过依赖安装使用，未复制其实现代码。来源 https://github.com/6tail/lunar-python 。历法回归样例参照该仓库 `test/EightCharTest.py` 的公开日期和预期四柱，大运/流年/流月/流日排盘调用其公开 `EightChar` / `Yun` API。
- **Pillow**：HPND（PIL Software License），通过依赖安装使用。来源 https://github.com/python-pillow/Pillow 。
- **GanzhiSans.otf / BaziSerif.ttf / BaziSans.ttf**：分别由 Noto Sans CJK SC Regular、Noto Serif SC Variable (VF) 与 Noto Sans SC Variable (VF) 裁剪、重命名，均遵循 SIL Open Font License 1.1。原字体版权保留在字体元数据中；许可见 `assets/fonts/LICENSE.txt`，来源及原始/输出 SHA-256 见 `assets/fonts/provenance.json`。Noto CJK 来源 https://github.com/notofonts/noto-cjk 。
- **传统概念与 28 条古籍规则**：《子平真诠》《穷通宝鉴》《滴天髓阐微》《三命通会》《渊海子平》相关公版原典章节、香港天文台历法基础说明，链接见 `references/`。`data/bazi_rules.json` 收录 28 条结构化格局与技法规则（附原典书名、章节与原文引句），插件的规则筛选门槛、分层权重评分模型、数据结构和现代宜忌为原创实现，未复制第三方商业实现或现代译注。
- **AstrBot 接口**：参照官方开发文档 https://docs.astrbot.app/dev/star/plugin-new.html 与工作区 `_agent_reference`，并核对官方仓库的命令解析、消息组件、会话与 OneBot 主动发送接口。插件代码未复制其他插件实现。
