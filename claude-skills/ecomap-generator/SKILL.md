---
name: ecomap-generator
description: 本人（仮名 displayCode）を真ん中に、禁忌・推奨ケア・特性・支える人・関わっている機関・親の担っている役割を、個人の側の DB から読んでエコマップ（Mermaid の図）にするスキル。「エコマップ」「関係図」「支援ネットワーク図」「ビジュアルで確認」などの話題で使う。読むだけ。
---

# ecomap-generator：エコマップ

**呼ぶ言い方：**「C-…… のエコマップを作ってください」

## 意義

本人を取り巻く関係と、安全に関わる情報を一枚の図にして、支援チームの共通の理解を助ける（計画 N-27g）。

## 決まり

- 道具は MCP `nest-personal` の `read_personal_cypher`（機関の名前は `nest-resource` の `read_resource_cypher`）。読むだけ
- 本人は仮名（`displayCode`）で示す。人は続柄と `personId` の末尾 4 字で示す（実名・電話は包みが返さない）
- **DB に無いものを図に足さない。** 見本の人・見本の機関で埋めない。照会が 0 件なら、その枝は描かず、図の下に「未確認」「登録なし」を書き分ける（`neo4j-support-db` の「読み方の決まり」4）
- **DB にあるものを図から省かない。** 照会が返した禁忌・推奨ケア・特性・支える人・関わり・親の役割は、全部描く。見やすさのためにまとめたり間引いたりしない。禁忌は必ず全部描き、図の下に件数を書く（図の節の数と合うことを確かめる）。図に描かないのは、終わった続柄・関わり（件数を図の下に書く）と、今の担い手でない人（区分を図の下に書く）だけ
- 未確定（`Pending`）の項目は点線でつなぎ、ラベルに「未確定」と添える
- 図のラベルは DB の文字をそのまま使うが、Mermaid の記号（`"`・`[`・`]`・`{`・`}`・`|`・`<`・`>`）は全角に置き換えてから入れる
- 前の版の D3 の動く図（HTML）、感情の推移のグラフ、リスクのバッジは外した（感情の項目は正典に無い。前の DB と前の分析の部品につながっていた）。動く図が要るなら、DB につながない描画の部品として作り直す（その計画はまだ無い）

## 照会

### 1. 図に載せるもの

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction) WHERE n.status IN ['Active', 'Pending']
WITH c, today, n ORDER BY CASE n.riskLevel WHEN 'LifeThreatening' THEN 0 WHEN 'Panic' THEN 1 ELSE 2 END, n.action, n.ngActionId
WITH c, today, collect(CASE WHEN n IS NULL OR (n.validTo IS NOT NULL AND n.validTo < today) THEN NULL
                            ELSE {action: n.action, riskLevel: n.riskLevel, status: n.status, validTo: n.validTo} END) AS ngActions,
     sum(CASE WHEN n.validTo IS NOT NULL AND n.validTo < today THEN 1 ELSE 0 END) AS expiredNgActions
OPTIONAL MATCH (c)-[:REQUIRES]->(p:CarePreference) WHERE p.status IN ['Active', 'Pending']
WITH c, today, ngActions, expiredNgActions,
     collect(CASE WHEN p IS NULL OR (p.validTo IS NOT NULL AND p.validTo < today) THEN NULL
                  ELSE {category: p.category, instruction: p.instruction, status: p.status, validTo: p.validTo} END) AS carePreferences,
     sum(CASE WHEN p.validTo IS NOT NULL AND p.validTo < today THEN 1 ELSE 0 END) AS expiredCarePreferences
OPTIONAL MATCH (c)-[:HAS_CONDITION]->(cd:Condition) WHERE cd.status IN ['Active', 'Pending']
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences,
     collect(CASE WHEN cd IS NULL THEN NULL ELSE {name: cd.name, status: cd.status} END) AS conditions
OPTIONAL MATCH (pp:Person)-[rt:RELATED_TO]->(c)
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, pp, rt,
     CASE WHEN rt IS NULL THEN NULL
          WHEN rt.until IS NOT NULL AND rt.until < today THEN 'Ended'
          WHEN rt.status = 'Inactive' AND pp.status = 'Inactive' AND rt.until IS NULL THEN 'Rejected'
          WHEN rt.status = 'Inactive' THEN 'Ended'
          WHEN rt.since IS NOT NULL AND rt.since > today THEN 'NotStarted'
          WHEN rt.until IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS rstate
ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 ELSE 1 END, rt.rank
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions,
     collect(CASE WHEN rstate IN ['Continuing', 'ContinuingUntil', 'NotStarted']
                  THEN {personId: pp.personId, kind: rt.kind, rank: rt.rank, status: rt.status, state: rstate,
                        since: rt.since, until: rt.until} END) AS people,
     sum(CASE WHEN rstate = 'Ended' THEN 1 ELSE 0 END) AS endedRelations
OPTIONAL MATCH (i:Involvement)-[:CONCERNS]->(c) WHERE i.status IN ['Active', 'Pending']
OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)
OPTIONAL MATCH (q:Person)-[:HAS_INVOLVEMENT]->(i)
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, i,
     collect(DISTINCT o.orgId) AS orgIds, collect(DISTINCT q.personId) AS personIds
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, i, orgIds, personIds,
     CASE WHEN i IS NULL THEN NULL
          WHEN i.howEnded IN ['Lapsed', 'DeclinedByPerson', 'EndedByAgency', 'Transitioned']
               OR (i.endDate IS NOT NULL AND i.endDate < today) THEN 'Ended'
          WHEN i.startDate IS NOT NULL AND i.startDate > today THEN 'NotStarted'
          WHEN i.howEnded = 'Unknown' THEN 'UnknownEnd'
          WHEN i.endDate IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS istate
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations,
     collect(CASE WHEN istate IN ['Continuing', 'ContinuingUntil', 'NotStarted', 'UnknownEnd']
                  THEN {kind: i.kind, guardianshipType: i.guardianshipType, service: i.serviceTypeName, orgIds: orgIds,
                        personIds: personIds, status: i.status, state: istate, startDate: i.startDate,
                        endDate: i.endDate} END) AS involvements,
     sum(CASE WHEN istate = 'Ended' THEN 1 ELSE 0 END) AS endedInvolvements
OPTIONAL MATCH (r:CareRole)-[:ROLE_FOR]->(c) WHERE r.status IN ['Active', 'Pending']
OPTIONAL MATCH (doer:Person)-[pf:PERFORMS]->(r)
OPTIONAL MATCH (doer)-[dr:RELATED_TO]->(c)
WITH c, today, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, involvements, endedInvolvements, r, doer, pf,
     count(dr) AS drels,
     sum(CASE WHEN dr.status IN ['Active', 'Pending'] AND (dr.until IS NULL OR dr.until >= today) THEN 1 ELSE 0 END) AS dlive,
     sum(CASE WHEN dr.kind = 'Parent' AND (dr.status = 'Inactive' OR dr.until < today) THEN 1 ELSE 0 END) AS dgoneParents
WITH c, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, involvements, endedInvolvements, r, doer, pf,
     CASE WHEN doer IS NULL THEN NULL
          WHEN pf.until IS NOT NULL AND pf.until < today THEN 'Ended'
          WHEN doer.status = 'Inactive' THEN 'Invalid'
          WHEN pf.since IS NOT NULL AND pf.since > today THEN 'NotStarted'
          WHEN drels > 0 AND dlive = 0 THEN 'RelationEnded'
          WHEN pf.until IS NOT NULL THEN 'ContinuingUntil'
          ELSE 'Continuing' END AS dstate,
     CASE WHEN doer IS NULL THEN NULL
          WHEN drels = 0 THEN 'NoRelation'
          WHEN dlive > 0 AND dgoneParents > 0 THEN 'ParentRelationEnded'
          ELSE NULL END AS dnote
WITH c, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, involvements, endedInvolvements, r,
     collect(CASE WHEN doer IS NULL THEN NULL
                  ELSE {personId: doer.personId, state: dstate, note: dnote, since: pf.since, until: pf.until} END) AS performers,
     sum(CASE WHEN dstate IN ['Continuing', 'ContinuingUntil'] THEN 1 ELSE 0 END) AS currentPerformers,
     count(pf) AS performerLinks,
     sum(CASE WHEN dstate = 'RelationEnded' THEN 1 ELSE 0 END) AS relationEndedPerformers
WITH c, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, involvements, endedInvolvements, r, performers,
     CASE WHEN currentPerformers > 0 THEN 'Performed'
          WHEN performerLinks = 0 THEN 'NotRecorded'
          WHEN relationEndedPerformers > 0 THEN 'PerformerRelationEnded'
          ELSE 'NoCurrentPerformer' END AS performerState
RETURN c.displayCode AS code, ngActions, expiredNgActions, carePreferences, expiredCarePreferences, conditions, people, endedRelations, involvements,
       endedInvolvements,
       collect(CASE WHEN r IS NULL THEN NULL ELSE {name: r.name, status: r.status, performerState: performerState,
               performers: performers} END) AS careRoles
```

**0 行は「仮名が見つからない」。** 図を描かず、そう伝える。「今日」は日本の日付（`Asia/Tokyo`）。0 件の枝は空のリストで返る。

- **失効したものは図に出さない。** 終わりの日（`validTo`）を過ぎた禁忌・推奨ケア（翌日から失効。当日までは有効。SEMANTICS SEM-EXP-01）は `ngActions`・`carePreferences` に入らず、**件数だけ**が `expiredNgActions`・`expiredCarePreferences` で返る。図の下に「失効した禁忌 … 件、失効した推奨ケア … 件。図には描いていない」と書く（0 件なら書かなくてよい）。中身は `neo4j-support-db` の照会 2・3 で見る。有効で終わりの日があるものは、ラベルに「（…… まで有効）」と添える
- `ngActions` は危険度の順（生命に関わる → パニックを招く → 不快・ストレス）で返る。**返った禁忌は必ず全部描く**
- `people`・`involvements` には今のものだけが入る。`state` が `ContinuingUntil` は「終了予定あり（`until`・`endDate` の日付）」、`NotStarted` は「開始前（`since`・`startDate` の日付）」とラベルに添える。`UnknownEnd`（終わったかどうか未確認）の関わりは点線でつなぎ、「終了未確認」と添える
- 終わった続柄・関わりは図に描かず、**件数（`endedRelations`・`endedInvolvements`）を図の下に書く**（「終わった続柄 … 件、終わった関わり … 件。図には描いていない」）。0 件なら書かなくてよい
- 同じ `personId` が `people` に複数あるとき（親でキーパーソンなど）は、一つの節にまとめて続柄を並べる
- 関わりの `orgIds` が空で `personIds` があるものは、個人が担っている（個人の後見人など）。その人の節（続柄と `personId` の末尾 4 字。`people` に無ければ「個人」）から「関わり」の線を引く。どちらも空なら「機関未確定」の節を描く。後見の関わりは類型（`guardianshipType`）を添える
- `careRoles[].performers` には登録された担い手が全部入り、区分（`state`）と添え書き（`note`）が付く（`resilience-checker` の照会 2 と同じ区分）。**今の担い手として描くのは `Continuing`・`ContinuingUntil` の人だけ**

| `state` | 今の担い手として描くか | 書き方 |
|---|---|---|
| `Continuing` | 描く | 担い手 |
| `ContinuingUntil` | 描く | 担い手（終了予定あり。`until` の日付を添える） |
| `RelationEnded` | 描かない | 担い手の続柄が終了（要確認）。本人との続柄がすべて終了か無効で、`PERFORMS` の終了日は未記入 |
| `NotStarted` | 描かない | 開始前（`since` の日付を添える） |
| `Ended` | 描かない | 終了（`until` が昨日以前） |
| `Invalid` | 描かない | 無効（却下か終了かは不明） |

| `note` | 書き方 |
|---|---|
| `NoRelation` | 続柄の登録なし（担い手には数える） |
| `ParentRelationEnded` | 要確認：親の続柄は終了か無効で、ほかの続柄が残っている |

- 役割の節のラベルは `careRoles[].performerState` で書き分ける。`Performed` は今の担い手を並べる。`PerformerRelationEnded` は「担い手の続柄が終了（要確認）」、`NoCurrentPerformer` は「今の担い手なし（登録された担い手は終了・無効・開始前だけ）」、`NotRecorded` は「今の担い手の登録なし」。「誰もしていない」と書かない
- 今の担い手として描かなかった人（`RelationEnded`・`NotStarted`・`Ended`・`Invalid`）は、役割ごとに図の下へ上の書き方で書く。黙って省かない

### 2. 機関の名前

```cypher-resource
MATCH (o:Organization)
WHERE o.orgId IN $orgIds
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, o.status AS status
```

渡した `orgId` のうち返らなかったものは、節を省かず「名前は資源の側に無い（orgId の末尾 4 字）」と描く。`status` が `Active` でない機関は「廃止・休止の届けあり」と添える。

### 3. 確認の状況と、取り消した数（0 件の枝の書き分け）

```cypher
MATCH (c:Client {displayCode: $code})
UNWIND ['NgAction', 'CarePreference', 'KeyPerson', 'Guardianship', 'Certificate', 'CareRole'] AS domain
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
- 図には、取り消したものの節を描かない。図の下に「未確認（取り消した禁忌が n 件）」のように、数だけを書く

## 図の形

```text
flowchart LR
  C(("C-……"))
  C -- 禁忌 --> NG1["🔴 生命に関わる：……"]
  C -. 禁忌（未確定） .-> NG2["🟡 パニックを招く：……（未確定）"]
  C -- 推奨ケア --> CP1["✅ ……"]
  C -- 特性 --> CD1["……"]
  P1["キーパーソン（1）…a1b2"] -- 支える --> C
  P2["キーパーソン（2）…c3d4（終了予定 2027-03-31）"] -- 支える --> C
  O1["相談：〇〇区役所"] -- 関わり --> C
  O2["医療：〇〇（終了未確認）"] -. 関わり .-> C
  P3["後見人（後見）…e5f6"] -- 関わり --> C
  R1["食事の用意（母）"] -- 親の役割 --> C
  R2["通院の付き添い（担い手の続柄が終了・要確認）"] -- 親の役割 --> C
```

図の下に、必ず次を書く：

```text
- 禁忌 … 件（照会が返した件数。全部を図に描いた）
- 失効した禁忌 … 件、失効した推奨ケア … 件（図には描いていない）
- 終わった続柄 … 件、終わった関わり … 件（図には描いていない）
- 親の役割ごとに、今の担い手として描かなかった人（担い手の続柄が終了（要確認）／開始前（日付）／終了／無効）
- 0 件の枝：未確認／確認済み（0 件）の書き分け（照会 3 の `confirmed` で決める。取り消しより後の確認が無い領域は「未確認（取り消した禁忌が n 件）」）
```

- 色の目安：禁忌は赤・黄・緑（生命に関わる・パニックを招く・不快・ストレス）、推奨ケアは青、支える人は灰、機関は緑
- 図は `.md` のファイル（Mermaid のブロック）にして渡す。外のサービスに上げない。PDF にするときは `html-to-pdf`

## 活用場面

ケース会議、担当の引き継ぎ、親なき後の備えの話し合い（`resilience-checker` と並べる）。

## 関連スキル

`neo4j-support-db`、`resilience-checker`、`visit-prep`
