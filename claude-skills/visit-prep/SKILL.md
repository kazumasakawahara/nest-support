---
name: visit-prep
description: 訪問・同行支援の前に、本人（仮名 displayCode、例 C-7K3M9Q）の禁忌・推奨ケア・特性・前回からの申し送り・更新期限を個人の側の DB から読み、短い訪問前ブリーフィングを作るスキル。「訪問準備」「訪問前に確認」「明日 C-… さんのところに行く」「同行支援の注意点」「ブリーフィング」などの発言時に使う。読むだけで、DB には書かない。
---

# visit-prep：訪問前ブリーフィング

## なぜ要るか

訪問で最も危ないのは「知らなかったこと」による事故。禁忌を知らずにパニックを招く、前回の問題を知らずに同じことを繰り返す、を防ぐ（計画 N-27b）。

## 道具と決まり

- 個人の側は MCP `nest-personal` の `read_personal_cypher`、機関の名前は `nest-resource` の `read_resource_cypher` で読む。読むだけ
- 本人は仮名（`displayCode`）で呼ぶ。名前は受け取らない（SEMANTICS SEM-REC-02）
- 包みは実名・電話・住所・生年月日・記録の原文を返さない。**連絡先の電話番号はブリーフィングに出せない。** 「連絡先は事業所の連絡網・紙の緊急連絡カードで確かめる」と書く
- 読み方の決まり（未確定の添え方、確度の出し方、0 件を「なし」と言わない）は `neo4j-support-db` の「読み方の決まり」と同じ
- 禁忌・推奨ケアの根拠（`evidence`）は、確度と情報源を必ず並べて日本語の表示名で出す（例：「伝聞／家族・親族」）。出どころ（他の機関の書面／他の機関の人から聞いた話／記録者の観察／機関の情報（出どころの記録なし））の決め方も `neo4j-support-db` の 2 と同じ（`provided`・`told`・`kind` で決める）
- 訪問の目的は職員から聞く。推し量って書かない

## 手順

1. 職員から仮名と訪問の目的・日を聞く
2. 下の照会 1〜4 を流す（`$code` に仮名、`$days` は 90）
3. 禁忌が 0 件なら、照会 4 で禁忌の確認（`Review`、領域 `NgAction`）があるか、取り消しより後の確認か（`confirmed`）を見る
4. 下の形でブリーフィングを書く。未確定（`Pending`）の項目には「未確定」と添える
5. 外出・同行支援なら「同行の追加の確認」も書く

## 照会

照会の「今日」は、どれも日本の日付（`Asia/Tokyo`）で決める。DB の時刻は UTC なので、引数の無い `date()` は使わない。

### 1. 禁忌と推奨ケア（安全を先に）

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction) WHERE n.status IN ['Active', 'Pending']
OPTIONAL MATCH (n)-[:EVIDENCED_BY]->(nr:Record) WHERE nr.status IN ['Active', 'Pending']
OPTIONAL MATCH (n)-[:IN_CONTEXT]->(ncd:Condition)
WITH c, today, n, nr, ncd, EXISTS { (nr)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (nr)-[:TOLD_BY]->(:Person) } AS told
WITH c, today, n, collect(DISTINCT {certainty: nr.certainty, informantKind: nr.informantKind, kind: nr.kind,
                             provided: provided, told: told}) AS ngEvidence, collect(DISTINCT ncd.name) AS ngContext
WITH c, today, collect(CASE WHEN n IS NULL THEN NULL ELSE {action: n.action, riskLevel: n.riskLevel, reason: n.reason,
       status: n.status, validTo: n.validTo, expired: n.validTo IS NOT NULL AND n.validTo < today,
       evidence: ngEvidence, context: ngContext} END) AS ngActions
OPTIONAL MATCH (c)-[:REQUIRES]->(p:CarePreference) WHERE p.status IN ['Active', 'Pending']
OPTIONAL MATCH (p)-[:EVIDENCED_BY]->(pr:Record) WHERE pr.status IN ['Active', 'Pending']
WITH today, ngActions, p, pr, EXISTS { (pr)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (pr)-[:TOLD_BY]->(:Person) } AS told
WITH today, ngActions, p, collect(DISTINCT {certainty: pr.certainty, informantKind: pr.informantKind, kind: pr.kind,
                                     provided: provided, told: told}) AS cpEvidence
RETURN ngActions, collect(CASE WHEN p IS NULL THEN NULL ELSE {category: p.category, instruction: p.instruction,
       priority: p.priority, status: p.status, validTo: p.validTo,
       expired: p.validTo IS NOT NULL AND p.validTo < today, evidence: cpEvidence} END) AS carePreferences
```

**失効**（`neo4j-support-db` の「読み方の決まり」8）：`expired` が真のものは失効した禁忌・推奨ケア。「絶対に避けること」「効果的な関わり方」には入れず、それぞれの段の終わりに、事実の文と終わりの日だけを短く出す（黙って落とさない）。`expired` は今日（日本の日付）で決めている。**訪問の日が先のときは、終わりの日（`validTo`）と訪問の日を比べる**：訪問の日が終わりの日より後なら、今日は有効でも「訪問の日には失効している（…… まで有効）」と添える。終わりの日があって有効なものには「（…… まで有効）」と添える。

### 2. 特性と、前回からの申し送り

```cypher
MATCH (c:Client {displayCode: $code})
OPTIONAL MATCH (c)-[:HAS_CONDITION]->(cd:Condition) WHERE cd.status IN ['Active', 'Pending']
WITH c, collect(DISTINCT {name: cd.name, status: cd.status}) AS conditions
OPTIONAL MATCH (s:SupportLog)-[:ABOUT]->(c) WHERE s.status IN ['Active', 'Pending']
WITH conditions, s ORDER BY s.date DESC
RETURN conditions, collect({date: s.date, situation: s.situation, action: s.action, effectiveness: s.effectiveness,
       nextAction: s.nextAction})[0..5] AS recentLogs
```

### 3. 支える人・関わっている機関・更新期限

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (p:Person)-[rt:RELATED_TO]->(c)
  WHERE rt.status IN ['Active', 'Pending'] AND (rt.until IS NULL OR rt.until >= today)
WITH c, today, p, rt,
     CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 'NotStarted'
          WHEN rt.until IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS rstate
ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 ELSE 1 END, rt.rank
WITH c, today, collect(CASE WHEN p IS NULL THEN NULL ELSE {personId: p.personId, kind: rt.kind, rank: rt.rank,
       status: rt.status, state: rstate, since: rt.since, until: rt.until} END) AS people
OPTIONAL MATCH (i:Involvement)-[:CONCERNS]->(c)
  WHERE i.status IN ['Active', 'Pending'] AND i.howEnded IN ['Ongoing', 'Unknown']
    AND (i.endDate IS NULL OR i.endDate >= today)
OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)
OPTIONAL MATCH (q:Person)-[:HAS_INVOLVEMENT]->(i)
WITH c, today, people, i, o, q,
     CASE WHEN i.startDate IS NOT NULL AND i.startDate > today THEN 'NotStarted'
          WHEN i.howEnded = 'Unknown' THEN 'UnknownEnd'
          WHEN i.endDate IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS istate
WITH c, today, people, collect(CASE WHEN i IS NULL THEN NULL ELSE {kind: i.kind, service: i.serviceTypeName, orgId: o.orgId,
       personId: q.personId, status: i.status, state: istate, startDate: i.startDate, endDate: i.endDate} END) AS involvements
OPTIONAL MATCH (c)-[:HAS_CERTIFICATE]->(ct:Certificate)
  WHERE ct.status = 'Active'
    AND (ct.nextRenewalDate IS NULL OR ct.nextRenewalDate <= today + duration({days: $days}))
WITH people, involvements, ct,
     CASE WHEN ct.nextRenewalDate IS NULL THEN 'NotRecorded'
          WHEN ct.nextRenewalDate < today THEN 'Overdue' ELSE 'Soon' END AS state
RETURN people, involvements, collect(DISTINCT CASE WHEN ct IS NULL THEN NULL
       ELSE {type: ct.type, nextRenewalDate: ct.nextRenewalDate, state: state} END) AS renewals
```

`state` の区分と未記入（`NotRecorded`）の書き方は `neo4j-support-db` の照会 8 と同じ。`renewals` が空なのは、期限の迫ったものも未記入のものも無いか、手帳・受給者証の登録そのものが無いとき。「更新は不要」と書かない。

支える人・関わり・更新期限の「今日」は日本の日付（`Asia/Tokyo`）で決める。終わった続柄（`until` が昨日以前）と、終わった関わり（終わり方が終了、または `endDate` が昨日以前）は出さない。区分（`state`）を必ず添える：`ContinuingUntil` は「終了予定あり（日付）」、`NotStarted` は「開始前（日付）」、`UnknownEnd` は「終わったかどうか未確認（今回の訪問で確かめる）」。`orgId` も `personId` も無い関わりは「機関未確定」、`personId` がある関わりは個人が担っている（個人の後見人など）。

機関の名前（`orgId` から）：

```cypher-resource
MATCH (o:Organization)
WHERE o.orgId IN $orgIds
RETURN o.orgId AS orgId, o.name AS name, o.status AS status
```

渡した `orgId` のうち返らなかったものは、「名前は資源の側に無い（orgId …）」と書いて、関わりそのものは出す。`status` が `Active` でない機関は「廃止・休止の届けあり」と添える。

### 4. 確認の状況と、取り消した数（0 件のとき）

```cypher
MATCH (c:Client {displayCode: $code})
UNWIND ['NgAction', 'CarePreference', 'KeyPerson'] AS domain
OPTIONAL MATCH (v:Review {domain: domain})-[:ABOUT]->(c) WHERE v.status = 'Active'
WITH c, domain, max(v.reviewedAt) AS lastReviewedAt, collect(DISTINCT v.informantKind) AS informantKinds
OPTIONAL MATCH (c)--(t)<-[:AUDIT_FOR]-(a:AuditLog)
  WHERE a.action = 'Inactivate' AND t.status = 'Inactive' AND (a.targetLabel = domain)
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
- 取り消した・差し戻した記録は、根拠に数えない（照会 1 は、有効か未確定の記録だけを読む）

## ブリーフィングの形

```text
## 訪問前ブリーフィング
対象：C-……　訪問日：……　目的：……（職員から聞いた言葉のまま）

### 絶対に避けること（生命に関わる → パニックを招く → 不快・ストレス）
- ……（根拠の確度・情報源：……（例：伝聞／家族・親族）、未確定なら「未確定」）
（失効したものがあるとき）▫️ 失効した禁忌：……（失効：2027-01-10 まで）。今は禁忌として扱わない。事実の文と終わりの日だけ
（有効 0 件で失効だけのとき）「有効 0 件・失効 … 件」と書き、失効の後の確認が無ければ 🚨 未確認
（有効な禁忌があり、取り消した禁忌もあるとき）取り消した禁忌が n 件（取り消したものの中身は出さない。数だけ）
（0 件で、取り消した禁忌があり、取り消しより後の確認が無いとき）🚨 未確認（取り消した禁忌が n 件）。取り消したものの中身は出さない。今回の訪問で聞き取る
（0 件で確認が無いとき）🚨 禁忌は未確認。避けることが無いとは確かめられていない。今回の訪問で聞き取る
（0 件で確認があるとき）✅ 確認済み（0 件）— 確認の日・情報源

### 効果的な関わり方
- 推奨ケア（優先度の順）／効果のあった支援記録
（失効したものがあるとき）▫️ 失効した推奨ケア：……（失効：…… まで）。今の関わり方として勧めない

### 特性
### 支える人・関わっている機関（連絡先は連絡網で確かめる）
### 前回からの申し送り（直近 5 件）
### 確認すべき期限（期限切れ・90 日以内の更新・期限が未記入（要確認））
```

## 同行の追加の確認（外出・同行支援のとき）

- パニックの引き金：禁忌の `context`（`IN_CONTEXT` の特性）から外出に関わるもの
- 落ち着ける方法：推奨ケアから、パニックのときの関わり方
- 持ち物（薬・緊急連絡カード・好きな物）は職員に確かめるよう書く。DB から推し量らない

## 出力

ファイルにするときは `html-to-pdf`。ファイルを外のサービスに上げない。

## 関連スキル

`neo4j-support-db`（詳しい照会）、`emergency-protocol`（緊急時）、`resilience-checker`（親なき後の診断）
