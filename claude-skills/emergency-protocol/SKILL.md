---
name: emergency-protocol
description: 緊急時対応プロトコル。本人（仮名 displayCode、例 C-7K3M9Q）の安全に関わる情報を、禁忌 → 推奨ケア → 支える人 → 医療 → 法的な代理 の順で個人の側の DB から読み、二次被害を防ぐ。「パニック」「自傷」「事故」「急病」「けが」「救急」「発作」「倒れた」「助けて」などの緊急の言葉、「C-… さんの緊急情報」「してはいけないことは？」で使う。読むだけ。
---

# emergency-protocol：緊急時対応

**呼ぶ言い方：**「C-…… が倒れました。緊急の情報を出してください」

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
3. **禁忌が 0 件のとき「なし」と言わない**：照会 3 の `confirmed` で決める。禁忌の確認（`Review`、領域 `NgAction`）が無ければ「🚨 禁忌は未確認。登録が無いだけで、禁忌が無いとは確かめられていない。慎重に動き、キーパーソンに確かめる」と出す。確認があれば「✅ 確認済み（0 件）— 確認の日・情報源」。「禁忌なし」「登録なし」「特にありません」と書かない
4. 確度は根拠の記録の確度を、その記録の情報源と必ず並べて、日本語の表示名で添える（例：「伝聞／家族・親族」。表示名は `docs/SEMANTICS.md` SEM-ENUM-01）。根拠が機関からの情報のときは、出どころ（他の機関の書面／他の機関の人から聞いた話／記録者の観察／機関の情報（出どころの記録なし））も添える（`provided`・`told`・`kind` で決める。決め方は `neo4j-support-db` の「読み方の決まり」2。SEM-REC-04）。食い違い（解決していない `CONTRADICTS`）があれば「食い違いあり」と添える
5. 「後見の関わりが 0 件」も、確認（領域 `Guardianship`）が無ければ「未確認」と出す
6. **失効した禁忌・推奨ケアを、黙って落とさない**（`expired` が true のもの。前は事実だったが、今は当てはまらないと職員が承認したもの）：有効なものを全部出した後に、「失効した禁忌」として短く出す。出すのは事実の文と終わりの日だけ（例：「卵を食べさせる（失効：2027-01-10 まで）」）。確度・理由・状況の印は付けない。失効したものを、今の禁忌と同じ強さで書かない。今も当てはまるかを迷ったら、キーパーソンに確かめる
7. **有効な禁忌が 0 件で、失効した禁忌があるとき**：確認（`Review`）があっても「確認済み（0 件）」とだけ言わない。「有効 0 件・失効 n 件」と出し、その下に失効したものを並べる。確認が無ければ、決まり 3 の「禁忌は未確認」に続けて、失効したものを並べる。推奨ケアも同じ
8. **禁忌は DB の文（`action`）のまま書く。** 見出しが「絶対にしないこと」なので、「〜しない」と言い換えない（否定が二重になり、急いで読むと取り違えるおそれがある）
9. **取り消した禁忌・推奨ケア**（そもそも事実でなかったと職員が承認したもの。状態は `Inactive`。SEMANTICS SEM-WDR-01）：照会 1 には出ない。取り消したものの中身は出さない。数の行「取り消した禁忌が n 件」を出すのは、**有効なものが 0 件の領域でだけ**（有効な禁忌があるときは、数の行を足さない。急いで読む人の目を、有効な禁忌から逸らさないため）。そのとき、取り消しより後の確認が無ければ（照会 3 の `confirmed` が偽）、確認の記録があっても「確認済み（0 件）」と言わず「🚨 未確認（取り消した禁忌が n 件）。慎重に動き、キーパーソンに確かめる」と出す。同じ時刻や前の確認は数えない。取り消した禁忌が 0 件でも、確認の記録が取り消されて残っていなければ「未確認」。推奨ケア・支える人・法的な代理も同じ
10. 取り消した・差し戻した記録は、根拠にも食い違いにも数えない（照会 1 は、有効か未確定の記録だけを読む）

## 照会

### 1. 緊急時の一括（禁忌・推奨ケア。全部出し、状況に当てはまるものに印を付ける）

`$situation` は状況の言葉（無ければ空の文字列 `''`）。印を付けて並べるためだけに使い、絞り込みには使わない。

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction)
  WHERE n.status IN ['Active', 'Pending']
OPTIONAL MATCH (n)-[:EVIDENCED_BY]->(nr:Record) WHERE nr.status IN ['Active', 'Pending']
OPTIONAL MATCH (x:Record)-[k:CONTRADICTS]->(n) WHERE k.resolvedAt IS NULL AND x.status IN ['Active', 'Pending']
WITH c, today, n, nr, k, EXISTS { (nr)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (nr)-[:TOLD_BY]->(:Person) } AS told
WITH c, today, n, collect(DISTINCT {certainty: nr.certainty, informantKind: nr.informantKind, kind: nr.kind,
                             provided: provided, told: told}) AS ngEvidence, count(DISTINCT k) AS ngOpen,
     (n.validTo IS NOT NULL AND n.validTo < today) AS ngExpired,
     $situation <> '' AND (coalesce(n.action, '') CONTAINS $situation OR coalesce(n.reason, '') CONTAINS $situation
                          OR ($situation CONTAINS 'パニック' AND n.riskLevel = 'Panic')) AS ngMatch
ORDER BY ngExpired, CASE n.riskLevel WHEN 'LifeThreatening' THEN 0 WHEN 'Panic' THEN 1 ELSE 2 END, ngMatch DESC, n.ngActionId
WITH c, today, collect(CASE WHEN n IS NULL THEN NULL ELSE {action: n.action, riskLevel: n.riskLevel, reason: n.reason,
       status: n.status, validTo: n.validTo, expired: ngExpired, evidence: ngEvidence, openContradictions: ngOpen,
       matchesSituation: ngMatch} END) AS ngActions
OPTIONAL MATCH (c)-[:REQUIRES]->(p:CarePreference)
  WHERE p.status IN ['Active', 'Pending']
WITH c, ngActions, p, (p.validTo IS NOT NULL AND p.validTo < today) AS cpExpired,
     $situation <> '' AND (coalesce(p.category, '') CONTAINS $situation OR coalesce(p.instruction, '') CONTAINS $situation) AS cpMatch
ORDER BY cpExpired, cpMatch DESC, CASE p.priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, p.carePreferenceId
RETURN c.bloodType AS bloodType, ngActions,
       collect(CASE WHEN p IS NULL THEN NULL ELSE {category: p.category, instruction: p.instruction, priority: p.priority,
       status: p.status, validTo: p.validTo, expired: cpExpired, matchesSituation: cpMatch} END) AS carePreferences
```

状況の言葉に「パニック」が入っていれば、言葉が一致しなくても、危険度が「パニックを招く」（`Panic`）の禁忌に印が付く。返った順のまま、全部出す。`ngActions` は、有効なものが先で、その中は危険度の順（生命に関わる → パニックを招く → 不快・ストレス）、同じ危険度の中では状況に当てはまるものが先。失効したもの（`expired` が true）は、その後に並ぶ。`carePreferences` も、有効なものが先で、その中は状況に当てはまるものが先、次に優先度の順。

失効の読み方（SEMANTICS SEM-EXP-01）：終わりの日（`validTo`）が空なら有効。終わりの日の当日までは有効で、翌日から失効。「今日」は日本の日付（`Asia/Tokyo`）。終わりの日が先の日付のもの（`expired` が false で `validTo` がある）は有効として出し、「（2027-03-31 まで有効）」と添える。

### 2. 支える人・医療・法的な代理

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (p:Person)-[rt:RELATED_TO]->(c)
  WHERE rt.status IN ['Active', 'Pending'] AND (rt.until IS NULL OR rt.until >= today)
WITH c, today, p, rt,
     CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 'NotStarted'
          WHEN rt.until IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS rstate
ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 WHEN 'PrimaryDoctor' THEN 2 ELSE 1 END, CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 1 ELSE 0 END, rt.rank
WITH c, today, collect(CASE WHEN p IS NULL THEN NULL ELSE {personId: p.personId, kind: rt.kind, rank: rt.rank,
       status: rt.status, state: rstate, since: rt.since, until: rt.until} END) AS people
OPTIONAL MATCH (i:Involvement)-[:CONCERNS]->(c)
  WHERE i.status IN ['Active', 'Pending'] AND i.howEnded IN ['Ongoing', 'Unknown']
    AND (i.endDate IS NULL OR i.endDate >= today)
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

「今日」は日本の日付（`Asia/Tokyo`）で決める。終わった続柄（`until` が昨日以前）と、終わった関わり（終わり方が終了、または `endDate` が昨日以前）は出さない。区分（`state`）は、人にも関わりにも必ず添える：

| `state` | 書き方 |
|---|---|
| `Continuing` | そのまま出す |
| `ContinuingUntil` | 「終了予定あり（日付）」と添える（続柄は `until`、関わりは `endDate`） |
| `NotStarted` | 「開始前（日付）」と添える（続柄は `since`、関わりは `startDate`）。今は頼れないかもしれない。開始前の人は、同じ種類の中で、今の人の後ろに並ぶ（先の日付の交代では、次の人が前の人と同じ順位にいる。2027-01-02 河原さん。台帳 G-179） |
| `UnknownEnd` | 「終わったかどうか未確認」と添える（関わりだけ） |

`orgId` も `personId` も無い関わりは「機関未確定」と出す。`personId` がある関わりは、個人が担っている（個人の後見人など）。

機関の名前：

```cypher-resource
MATCH (o:Organization)
WHERE o.orgId IN $orgIds
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, o.status AS status
```

渡した `orgId` のうち返らなかったものは、「名前は資源の側に無い（orgId …）」と書いて、関わりそのものは出す。`status` が `Active` でない機関は「廃止・休止の届けあり」と添える。

### 3. 確認の状況と、取り消した数（0 件のとき）

```cypher
MATCH (c:Client {displayCode: $code})
UNWIND ['NgAction', 'CarePreference', 'KeyPerson', 'Guardianship'] AS domain
OPTIONAL MATCH (v:Review {domain: domain})-[:ABOUT]->(c) WHERE v.status = 'Active'
WITH c, domain, max(v.reviewedAt) AS lastReviewedAt, collect(DISTINCT v.informantKind) AS informantKinds
OPTIONAL MATCH (c)--(t)<-[:AUDIT_FOR]-(a:AuditLog)
  WHERE a.action = 'Inactivate' AND t.status = 'Inactive' AND (a.targetLabel = domain OR (domain = 'Guardianship' AND a.targetLabel = 'Involvement' AND t.kind = 'Guardianship'))
WITH c, domain, lastReviewedAt, informantKinds, count(DISTINCT t) AS items, max(a.at) AS itemsAt
OPTIONAL MATCH (p:Person)-[rt:RELATED_TO]->(c)
  WHERE domain = 'KeyPerson' AND rt.kind = 'KeyPerson' AND rt.status = 'Inactive'
OPTIONAL MATCH (b:AuditLog)-[:AUDIT_FOR]->(p) WHERE b.action = 'Inactivate' AND b.targetLabel = 'RELATED_TO'
WITH c, domain, lastReviewedAt, informantKinds, items, itemsAt,
     count(DISTINCT CASE WHEN b IS NULL THEN NULL ELSE p END) AS people, max(b.at) AS peopleAt
WITH c, domain, lastReviewedAt, informantKinds, items + people AS withdrawn,
     CASE WHEN itemsAt IS NULL THEN peopleAt WHEN peopleAt IS NULL OR peopleAt < itemsAt THEN itemsAt ELSE peopleAt END AS lastWithdrawnAt
OPTIONAL MATCH (:Person)-[et:RELATED_TO]->(c)
  WHERE domain = 'KeyPerson' AND et.kind = 'KeyPerson' AND et.status = 'Active' AND et.until < date({timezone: 'Asia/Tokyo'})
WITH c, domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, count(et) AS kpEnded, max(et.until) AS kpEndedOn
OPTIONAL MATCH (eg:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c)
  WHERE domain = 'Guardianship' AND eg.status = 'Active'
    AND (NOT eg.howEnded IN ['Ongoing', 'Unknown'] OR eg.endDate < date({timezone: 'Asia/Tokyo'}))
WITH domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, kpEnded, kpEndedOn,
     count(eg) AS gdEnded, max(eg.endDate) AS gdEndedOn,
     sum(CASE WHEN eg IS NOT NULL AND eg.endDate IS NULL THEN 1 ELSE 0 END) AS endedUndated
WITH domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, endedUndated, kpEnded + gdEnded AS ended,
     CASE WHEN domain = 'KeyPerson' THEN kpEndedOn ELSE gdEndedOn END AS lastEndedOn
RETURN domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, ended, lastEndedOn, endedUndated,
       lastReviewedAt IS NOT NULL AND (lastWithdrawnAt IS NULL OR lastReviewedAt > lastWithdrawnAt)
       AND endedUndated = 0
       AND CASE WHEN lastReviewedAt IS NULL OR lastEndedOn IS NULL THEN true
                ELSE date({date: datetime({datetime: lastReviewedAt, timezone: 'Asia/Tokyo'})}) > lastEndedOn END AS confirmed
```

領域ごとに、最後の確認（`lastReviewedAt`）、取り消した数（`withdrawn`）、確認済みと言えるか（`confirmed`）を返す。

`confirmed` が真の領域だけ、0 件のときに「確認済み（0 件）」と言える。時刻を自分で比べず、`confirmed` で決める。取り消しの読み方（SEMANTICS SEM-WDR-01）：

- `withdrawn` は、その領域で取り消したもの（そもそも事実でなかったと職員が承認したもの。取り違え・別人の書面・読み違い）の数。**取り消したものの中身は、どの照会でも出さない**。数だけを出す
- 取り消しがあった領域（`withdrawn` が 1 以上）で有効なものが 0 件のときは、取り消しより後の確認（`reviewedAt` が `lastWithdrawnAt` より後）が無ければ「未確認（取り消した禁忌が n 件）」と出す。同じ時刻・前の確認は数えない
- `withdrawn` が 0 でも、`confirmed` が偽なら「未確認」（確認の記録が取り消されて、残っていないことがある）
- `ended` は、終わったキーパーソン（`until` が昨日以前）の数。**確認の後に終わった人がいて、今のキーパーソンが 0 人のときは、「確認済み（0 件）」と言わず「未確認（終わった人が n 人）」と出す**（`confirmed` が偽になる。最後の終わりの日 `lastEndedOn` より後の日の確認だけを数える。同じ日の確認は数えない。正典 v0.18。SEMANTICS SEM-HND-01）。ほかの領域では `ended` は 0
- 後見も同じ形で読む（2027-01-02 河原さん。台帳 G-177）。領域 `Guardianship` の `ended` は、終わった後見（状態は有効で、終わり方が終了か、終わりの日 `endDate` が昨日以前）の数。**確認の後に終わった後見があって、今の後見が 0 件のときは、「確認済み（0 件）」と言わず「未確認（終わった後見が n 件）」と出す**（最後の終わりの日より後の日の確認だけを数える）。`endedUndated` は、そのうち終わりの日が書かれていないものの数。1 以上なら、いつ終わったかを確認の日と比べられないので、確認があっても `confirmed` は偽になる。「未確認（終わった後見が n 件。終わりの日の記入なし）」と出す
- この照会は、禁忌の理由（`reason`）を読む照会と分けて流す（照会口は、操作の記録と `reason` が同じ文にあると止める）

## 出力の形

```text
⚠️ 緊急対応情報：C-……（血液型：……。記録があるときだけ）
📇 連絡先・氏名・住所・年齢は、手元の緊急連絡カードで確かめる。Claude からは出せない

🚫 1. 禁忌（絶対にしないこと）
⚠️🔴【生命に関わる】……（確度・情報源・未確定・食い違い。状況に当てはまるものは頭に「★今の状況」）
⚠️🟡【パニックを招く】……
⚠️🟢【不快・ストレス】……
（0 件の扱いは「安全の決まり」3。有効 0 件で失効があるときは「安全の決まり」7）
▫️ 失効した禁忌（前は禁忌だった。今は当てはまらないと承認されたもの。事実の文と終わりの日だけ）
　・……（失効：2027-01-10 まで）
（有効な禁忌が 0 件で、取り消しより後の確認が無いときだけ）🚨 未確認（取り消した禁忌が n 件）。慎重に動き、キーパーソンに確かめる

✅ 2. 推奨ケア（こうすると落ち着く）
（有効なものを先に。終わりの日が先のものは「（…まで有効）」と添える）
▫️ 失効した推奨ケア（事実の文と終わりの日だけ）
📞 3. 支える人（キーパーソン → 家族ほか。続柄と順位だけ）
🏥 4. 医療（機関の名前・主治医の続柄の人）
⚖️ 5. 法的な代理（類型・機関の名前。0 件で確認が無ければ「未確認」）
```

救急隊に伝えるときは、禁忌のうち医療の処置に関わるもの（生命に関わる禁忌）と、医療の機関を先に短くまとめる。失効した禁忌は、救急隊に伝えるまとめには入れず、「失効した禁忌がある（n 件）」とだけ添える。

## 関連スキル

`neo4j-support-db`（詳しい照会）、`visit-prep`、`insight-agent`（予兆の分析。リスクが高いと出たら、このスキルの照会 1 を先に流す）
