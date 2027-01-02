---
name: insight-agent
description: 支援記録（SupportLog）の積み重ねから、効果のなくなってきた場面、同じ場面での不調の繰り返し、効果のあった関わり方、職員ごとの記録の偏りを本人（仮名 displayCode）ごとに読み、「予兆」として管理者に報告するスキル。「最近の変化」「様子がおかしい」「予兆」「リスク分析」「トレンド」「スタッフの状況」などの話題で使う。読むだけ。
---

# insight-agent：予兆の分析

**呼ぶ言い方：**「C-…… の最近の変化を見てください」

## 意義と決まり

支援記録の小さな変化から、悪化の兆しや、うまくいっている関わり方を早めに見つける（計画 N-27h）。

- 道具は MCP `nest-personal` の `read_personal_cypher`。読むだけ
- 本人は仮名（`displayCode`）、職員は `staffId` で示す
- **数字を出し、判断は職員に渡す。** 「リスクが高い」と決める数え方（閾値）は決まっていない。比べる日数（`$days`）は職員に聞く。こちらで決めない
- 件数が少ないとき（目安として比べる期間のどちらかが 5 件未満）は「記録が少なく、変化と言えない」と書く
- 感情の推移（前の版の Emotion Drift）は行わない。感情・きっかけの項目は正典に無い（原文に無い評価を足さないため。N-26）
- 効果のあった関わり方を推奨ケアにするのは、このスキルではしない。職員が根拠の記録を添えて、`narrative-extractor` の案からゲートで登録する（推奨ケアには根拠の記録が要る。台帳 G-63）
- 職員が「危ない」と判断したら、`emergency-protocol` の照会 1 を先に流す

## 照会

照会の「今日」は、どれも日本の日付（`Asia/Tokyo`）で決める。DB の時刻は UTC なので、引数の無い `date()` は使わない。

### 1. 効果の推移（直近の期間と、その前の同じ長さの期間）

```cypher
MATCH (s:SupportLog)-[:ABOUT]->(c:Client {displayCode: $code})
WITH s, date({timezone: 'Asia/Tokyo'}) AS today
WHERE s.status = 'Active' AND s.date >= today - duration({days: 2 * $days})
WITH s, CASE WHEN s.date >= today - duration({days: $days}) THEN 'Recent' ELSE 'Before' END AS period
RETURN period, count(*) AS logs,
       sum(CASE s.effectiveness WHEN 'Effective' THEN 1 ELSE 0 END) AS effective,
       sum(CASE s.effectiveness WHEN 'Ineffective' THEN 1 ELSE 0 END) AS ineffective
ORDER BY period
```

### 2. 同じ場面での不調の繰り返し

```cypher
MATCH (s:SupportLog)-[:ABOUT]->(c:Client {displayCode: $code})
WHERE s.status = 'Active' AND s.effectiveness = 'Ineffective' AND s.date >= date({timezone: 'Asia/Tokyo'}) - duration({days: $days})
RETURN s.situation AS situation, count(*) AS times, collect(s.action)[0..5] AS actions, max(s.date) AS lastDate
ORDER BY times DESC
```

不調の場面が禁忌の場面と重なっていないかは、`neo4j-support-db` の照会 2（禁忌）と並べて職員が見る。

### 3. 効果のあった関わり方

```cypher
MATCH (s:SupportLog)-[:ABOUT]->(c:Client {displayCode: $code})
WHERE s.status = 'Active' AND s.effectiveness = 'Effective'
WITH s.situation AS situation, s.action AS action, count(*) AS times, max(s.date) AS lastDate,
     date({timezone: 'Asia/Tokyo'}) AS today
WHERE times >= $minTimes
OPTIONAL MATCH (c2:Client {displayCode: $code})-[:REQUIRES]->(p:CarePreference)
  WHERE (p.status = 'Pending' OR (p.status = 'Active' AND NOT (p.validTo IS NOT NULL AND p.validTo < today)))
    AND p.instruction CONTAINS action
RETURN situation, action, times, lastDate, count(p) > 0 AS alreadyCarePreference
ORDER BY times DESC
```

`alreadyCarePreference` が偽で回数が多いものは、推奨ケアの候補として職員に知らせる（登録はしない）。`alreadyCarePreference` は、有効な推奨ケアと未確定の推奨ケアだけを見る。**失効した推奨ケア**（終わりの日 `validTo` の翌日から失効。当日までは有効。「今日」は日本の日付。SEMANTICS SEM-EXP-01）は**登録済みと数えない**。前に登録され、失効した関わり方がまた効いているなら、候補として職員に知らせる。

### 4. 職員ごとの記録の数（負担の偏り）

```cypher
MATCH (s:SupportLog)-[:AUTHORED_BY]->(st:Staff)
WHERE s.status = 'Active' AND s.date >= date({timezone: 'Asia/Tokyo'}) - duration({days: $days})
OPTIONAL MATCH (s)-[:ABOUT]->(c:Client)
RETURN st.staffId AS staffId, count(DISTINCT s) AS logs, count(DISTINCT c) AS clients,
       sum(CASE s.effectiveness WHEN 'Ineffective' THEN 1 ELSE 0 END) AS ineffective
ORDER BY logs DESC
```

### 5. 全員の一括の見渡し（期間内に記録の無い本人も必ず出す）

```cypher
MATCH (c:Client)
WHERE c.status IN ['Active', 'Pending']
OPTIONAL MATCH (s:SupportLog)-[:ABOUT]->(c) WHERE s.status IN ['Active', 'Pending']
WITH c, s, s.date >= date({timezone: 'Asia/Tokyo'}) - duration({days: $days}) AS inPeriod
WITH c, sum(CASE WHEN inPeriod AND s.status = 'Active' THEN 1 ELSE 0 END) AS logs,
     sum(CASE WHEN inPeriod AND s.status = 'Active' AND s.effectiveness = 'Ineffective' THEN 1 ELSE 0 END) AS ineffective,
     sum(CASE WHEN s.status = 'Pending' THEN 1 ELSE 0 END) AS pendingLogs,
     max(CASE WHEN s.status = 'Active' THEN s.date END) AS lastLog
RETURN c.displayCode AS code, logs, ineffective, pendingLogs, lastLog,
       CASE WHEN lastLog IS NULL THEN 'NeverRecorded' WHEN logs = 0 THEN 'NoRecentLog' ELSE 'Recorded' END AS state
ORDER BY CASE WHEN lastLog IS NULL THEN 0 WHEN logs = 0 THEN 1 ELSE 2 END, ineffective DESC, logs DESC, lastLog, code
```

記録の途切れも予兆として、先に挙げる。`state` は「記録が一度も無い」（`NeverRecorded`）・「期間内に記録が無い」（`NoRecentLog`。最後の記録の日 `lastLog` を添える）・「記録あり」（`Recorded`）と分けて出す。`logs`・`ineffective`・`lastLog` は確定した記録だけを数える。`pendingLogs`（期間を問わない）が 1 以上なら「未確定の記録が … 件ある」と添え、記録が無いと言い切らない。記録が無いことを「変わりなし」「安定」と書かない。

## 報告の形

```text
### 📢 予兆の報告：C-……（期間：直近 … 日と、その前の … 日）
#### 効果の推移（件数と、効果なしの数。記録が少なければそう書く）
#### 同じ場面での不調の繰り返し
#### 効果のあった関わり方（推奨ケアの候補。登録はしていない）
#### 記録の途切れ（全体のとき。記録が一度も無い本人・期間内に記録の無い本人と、最後の記録の日）
#### 職員の記録の偏り（全体のとき）
#### 職員に確かめてほしいこと（判断は職員。危ないと判断したら emergency-protocol）
```

## 関連スキル

`emergency-protocol`、`neo4j-support-db`、`narrative-extractor`（推奨ケアの案）、`data-quality-agent`
