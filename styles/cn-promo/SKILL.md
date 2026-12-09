---
name: cn-promo
description: 用“贴纸综艺”风格做竖屏带货营销口播（抖音/视频号/小红书）：钩子标题条、关键词色块字幕、花字、卖点砸卡、价格牌、结尾提问、6 种转场和按类配的音效。片型是营销口播且没有频道风格包时默认使用。
license: LicenseRef-All-Rights-Reserved
---

# cn-promo 带货营销口播

先读 [DESIGN.md](DESIGN.md) 和 [MOTION.md](MOTION.md)，组件参数查 [elements/README.md](elements/README.md)，接入照 [integration/hyperframes/INTEGRATION.md](integration/hyperframes/INTEGRATION.md) 和 `demo-scene/`。

## 做的顺序

1. **定配色**：看素材主色，选 `hot / volt / candy` 里和素材底色拉得开的一套（暖素材用 volt）；品牌有高饱和品牌色就替换主色。
2. **剪口播**：按句切，句间停顿 >0.3 秒剪掉；列出每句的片中起止时间，写成 `subs.js`（`[{text,start,end,keywords}]`）。
3. **分镜**：先定招牌镜头——钩子（0–2.5 秒：舞台底 + 抠像人物 + 标题条 + 第一个花字）和结尾（舞台底 + 提问 + 气泡 + 箭头）。中间按“痛点 → 解决 → 卖点 1/2/3 → 价格”排，每个卖点一张砸卡，画框里放在动的产品画面。
4. **转场**：每个切点按 MOTION.md 的表选；硬切外同一种 ≤1/3。
5. **花字**：每 3–5 秒 1 个，只给痛点、数字、卖点词、问题；花字说过的句子不出字幕。
6. **先做钩子 3–4 秒**，`hyperframes snapshot --at` 看帧满意了再铺全片。
7. **音效**：按 MOTION.md 的种类表，从用户的音效库挑；先量峰值、归一，再对动作放；同一文件 ≤3 次。
8. **自查**：`hyperframes check` 连跑三次 0 错误；`snapshot` 看每个切点前后；渲染后用 `tools/media/frames.py` 出接触表、`tools/check.py` 查黑帧静音。按 MOTION.md 末尾 8 条逐条过。

## 规矩

- 价格、参数、“0 滴”这类说法要有依据；示范或虚构产品必须标“示范价格”，示意画面不冒充实测。
- 不用 `data-motion-blur`；子合成宿主写 z-index（原因见 INTEGRATION.md）。
- 字体只用包里两款，缺了就报错，不换系统字体。
- 只在一条 15 秒示范上验证过；长片、剪辑台里手改、其他引擎版本没测，不要说成“已验收”。
