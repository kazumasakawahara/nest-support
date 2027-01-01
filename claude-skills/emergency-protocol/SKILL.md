---
name: emergency-protocol
description: 緊急時対応プロトコル。本人（仮名 displayCode、例 C-7K3M9Q）の安全に関わる情報を、禁忌 → 推奨ケア → 支える人 → 医療 → 法的な代理 の順で個人の側の DB から読み、二次被害を防ぐ。「パニック」「自傷」「事故」「急病」「けが」「救急」「発作」「倒れた」「助けて」などの緊急の言葉、「C-… さんの緊急情報」「してはいけないことは？」で使う。読むだけ。
---

# emergency-protocol：緊急時対応

## 最重要

人命に関わる情報を扱う。**禁忌を最初に出さないと二次被害のおそれがある**（計画 N-27c）。

- **読むだけ。** 緊急時に書き込みはしない
- 本人は仮名（`displayCode`）で呼ぶ。名前は受け取らない（SEMANTICS SEM-REC-02）。仮名が分からなければ、職員に仮名を確かめてもらう（名前で探さない）
- 道具は MCP `nest-personal` の `read_personal_cypher`（機関の名前は `nest-resource` の `read_resource_cypher`）
- **包みは実名・電話・住所・生年月日を返さない。** 連絡先の電話番号、救急隊に伝える氏名・住所・年齢は、Claude からは出せない。「出せない」だけで終わらせず、確かめる場所（手元の緊急連絡カード）を一行で出力の頭に書く。SOS の画面は案内しない（助けを呼ぶボタンだけで、禁忌も連絡先も出ない）

## 出す順（変えない）

1. 🚫 禁忌（生命に関わる → パニックを招く → 不快・ストレス）
2. ✅ 推奨ケア（その場を落ち着かせる）
3. 📞 支える人（キーパーソンを先に、`rank` の順。続柄だけ。電話は連絡網で）
4. 🏥 医療（医療の関わりの機関、主治医の続柄の人）
5. ⚖️ 法的な代理（後見・保佐・補助・任意後見、任意代理）

## 安全の決まり

1. **状況で絞らない。禁忌も推奨ケアも必ず全部出す**：職員が状況（パニック・食事・入浴など）を言ったら、照会 1 の `$situation` に入れる。当てはまるもの（`matchesSituation` が true）に「★今の状況」と印を付けるだけで、当てはまらないものも省かない。言葉の一致で見ているだけなので、印が無いものを「今は関係ない」と書かない
2. **未確定**（`Pending`）の禁忌も出す。「未確定」と添える
3. **禁忌が 0 件のとき「なし」と言わない**：禁忌の確認（`Review`、領域 `NgAction`）が無ければ「🚨 禁忌は未確認。登録が無いだけで、禁忌が無いとは確かめられていない。慎重に動き、キーパーソンに確かめる」と出す。確認があれば「✅ 確認済み（0 件）— 確認の日・情報源」。「禁忌なし」「登録なし」「特にありません」と書かない
4. 確度は根拠の記録の確度を、その記録の情報源と必ず並べて、日本語の表示名で添える（例：「伝聞／家族・親族」。表示名は `docs/SEMANTICS.md` SEM-ENUM-01）。根拠が機関からの情報のときは、出どころ（他の機関の書面／他の機関の人から聞いた話／記録者の観察／機関の情報（出どころの記録なし））も添える（`provided`・`told`・`kind` で決める。決め方は `neo4j-support-db` の「読み方の決まり」2。SEM-REC-04）。食い違い（解決していない `CONTRADICTS`）があれば「食い違いあり」と添える
5. 「後見の関わりが 0 件」も、確認（領域 `Guardianship`）が無ければ「未確認」と出す
6. **禁忌は DB の文（`action`）のまま書く。** 見出しが「絶対にしないこと」なので、「〜しない」と言い換えない（否定が二重になり、急いで読むと取り違えるおそれがある）

## 照会

### 1. 緊急時の一括（禁忌・推奨ケア。全部出し、状況に当てはまるものに印を付ける）

`$situation` は状況の言葉（無ければ空の文字列 `''`）。印を付けて並べるためだけに使い、絞り込みには使わない。

```cypher
MATCH (c:Client {displayCode: $code})
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction)
  WHERE n.status IN ['Active', 'Pending']
OPTIONAL MATCH (n)-[:EVIDENCED_BY]->(nr:Record)
OPTIONAL MATCH (x:Record)-[k:CONTRADICTS]->(n) WHERE k.resolvedAt IS NULL
WITH c, n, nr, k, EXISTS { (nr)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (nr)-[:TOLD_BY]->(:Person) } AS told
WITH c, n, collect(DISTINCT {certainty: nr.certainty, informantKind: nr.informantKind, kind: nr.kind,
                             provided: provided, told: told}) AS ngEvidence, count(DISTINCT k) AS ngOpen,
     $situation <> '' AND (coalesce(n.action, '') CONTAINS $situation OR coalesce(n.reason, '') CONTAINS $situation
                          OR ($situation CONTAINS 'パニック' AND n.riskLevel = 'Panic')) AS ngMatch
ORDER BY CASE n.riskLevel WHEN 'LifeThreatening' THEN 0 WHEN 'Panic' THEN 1 ELSE 2 END, ngMatch DESC, n.ngActionId
WITH c, collect(CASE WHEN n IS NULL THEN NULL ELSE {action: n.action, riskLevel: n.riskLevel, reason: n.reason,
       status: n.status, evidence: ngEvidence, openContradictions: ngOpen, matchesSituation: ngMatch} END) AS ngActions
OPTIONAL MATCH (c)-[:REQUIRES]->(p:CarePreference)
  WHERE p.status IN ['Active', 'Pending']
WITH c, ngActions, p,
     $situation <> '' AND (coalesce(p.category, '') CONTAINS $situation OR coalesce(p.instruction, '') CONTAINS $situation) AS cpMatch
ORDER BY cpMatch DESC, CASE p.priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, p.carePreferenceId
RETURN c.bloodType AS bloodType, ngActions,
       collect(CASE WHEN p IS NULL THEN NULL ELSE {category: p.category, instruction: p.instruction, priority: p.priority,
       status: p.status, matchesSituation: cpMatch} END) AS carePreferences
```

状況の言葉に「パニック」が入っていれば、言葉が一致しなくても、危険度が「パニックを招く」（`Panic`）の禁忌に印が付く。返った順のまま、全部出す。`ngActions` は危険度の順（生命に関わる → パニックを招く → 不快・ストレス）で、同じ危険度の中では状況に当てはまるものが先。`carePreferences` は状況に当てはまるものが先、次に優先度の順。

### 2. 支える人・医療・法的な代理

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (p:Person)-[rt:RELATED_TO]->(c)
  WHERE rt.status IN ['Active', 'Pending'] AND (rt.until IS NULL OR rt.until > today)
WITH c, today, p, rt,
     CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 'NotStarted'
          WHEN rt.until IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS rstate
ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 WHEN 'PrimaryDoctor' THEN 2 ELSE 1 END, rt.rank
WITH c, today, collect(CASE WHEN p IS NULL THEN NULL ELSE {personId: p.personId, kind: rt.kind, rank: rt.rank,
       status: rt.status, state: rstate, since: rt.since, until: rt.until} END) AS people
OPTIONAL MATCH (i:Involvement)-[:CONCERNS]->(c)
  WHERE i.status IN ['Active', 'Pending'] AND i.howEnded IN ['Ongoing', 'Unknown']
    AND (i.endDate IS NULL OR i.endDate > today)
    AND i.kind IN ['Medical', 'Guardianship', 'AgencyContract']
OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)
OPTIONAL MATCH (q:Person)-[:HAS_INVOLVEMENT]->(i)
WITH people, i, o, q,
     CASE WHEN i.startDate IS NOT NULL AND i.startDate > today THEN 'NotStarted'
          WHEN i.howEnded = 'Unknown' THEN 'UnknownEnd'
          WHEN i.endDate IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS istate
RETURN people, collect(CASE WHEN i IS NULL THEN NULL ELSE {kind: i.kind, guardianshipType: i.guardianshipType,
       service: i.serviceTypeName, orgId: o.orgId, personId: q.personId, status: i.status, state: istate,
       startDate: i.startDate, endDate: i.endDate} END) AS involvements
```

「今日」は日本の日付（`Asia/Tokyo`）で決める。終わった続柄（`until` が今日以前）と、終わった関わり（終わり方が終了、または `endDate` が今日以前）は出さない。区分（`state`）は、人にも関わりにも必ず添える：

| `state` | 書き方 |
|---|---|
| `Continuing` | そのまま出す |
| `ContinuingUntil` | 「終了予定あり（日付）」と添える（続柄は `until`、関わりは `endDate`） |
| `NotStarted` | 「開始前（日付）」と添える（続柄は `since`、関わりは `startDate`）。今は頼れないかもしれない |
| `UnknownEnd` | 「終わったかどうか未確認」と添える（関わりだけ） |

`orgId` も `personId` も無い関わりは「機関未確定」と出す。`personId` がある関わりは、個人が担っている（個人の後見人など）。

機関の名前：

```cypher-resource
MATCH (o:Organization)
WHERE o.orgId IN $orgIds
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, o.status AS status
```

渡した `orgId` のうち返らなかったものは、「名前は資源の側に無い（orgId …）」と書いて、関わりそのものは出す。`status` が `Active` でない機関は「廃止・休止の届けあり」と添える。

### 3. 確認の状況（0 件のとき）

```cypher
MATCH (v:Review)-[:ABOUT]->(c:Client {displayCode: $code})
WHERE v.status = 'Active' AND v.domain IN ['NgAction', 'CarePreference', 'KeyPerson', 'Guardianship']
RETURN v.domain AS domain, max(v.reviewedAt) AS lastReviewedAt, collect(DISTINCT v.informantKind) AS informantKinds
```

## 出力の形

```text
⚠️ 緊急対応情報：C-……（血液型：……。記録があるときだけ）
📇 連絡先・氏名・住所・年齢は、手元の緊急連絡カードで確かめる。Claude からは出せない

🚫 1. 禁忌（絶対にしないこと）
⚠️🔴【生命に関わる】……（確度・情報源・未確定・食い違い。状況に当てはまるものは頭に「★今の状況」）
⚠️🟡【パニックを招く】……
⚠️🟢【不快・ストレス】……
（0 件の扱いは「安全の決まり」3）

✅ 2. 推奨ケア（こうすると落ち着く）
📞 3. 支える人（キーパーソン → 家族ほか。続柄と順位だけ）
🏥 4. 医療（機関の名前・主治医の続柄の人）
⚖️ 5. 法的な代理（類型・機関の名前。0 件で確認が無ければ「未確認」）
```

救急隊に伝えるときは、禁忌のうち医療の処置に関わるもの（生命に関わる禁忌）と、医療の機関を先に短くまとめる。

## 関連スキル

`neo4j-support-db`（詳しい照会）、`visit-prep`、`insight-agent`（予兆の分析。リスクが高いと出たら、このスキルの照会 1 を先に流す）
