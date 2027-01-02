---
name: support-circle-check
description: 「支援の輪の確認事項」（7 章 27 項目）を、本人（仮名 displayCode、例 C-7K3M9Q）ごとに、記録から分かることを添えた PDF にするスキル。読むだけで、DB に書かない。答え（はい・いいえ）は空けて出し、職員が紙に書く。「支援の輪の確認事項を出して」「確認事項の PDF」「輪の点検の紙を作って」で使う。
---

# 支援の輪の確認事項を、本人ごとに出す

意思決定支援者・計画相談担当者が、担当者会議や面談の前に手元で開く紙を作る。27 項目を元の文のまま並べ、項目ごとに「記録から分かること」を添える。**全部に「はい」が並ぶことは目的ではない。空欄が見つかったときが、この一覧の役に立った時。**

## 受け持ち（変えない）

| だれ | すること |
|---|---|
| Claude | 照会口で読む。どの記録をどの項目の材料にするかを選び、短い文にまとめる。見立ての案を書く |
| プログラム | 27 項目を元の文のまま全部並べる。答えの欄を空ける。仮名だけで出す。禁忌の有効・未確定・失効、「未確認」と「確認済み（0 件）」を分ける |
| 職員 | 読んで直す。答え（はい・いいえ）を紙に書く。次の一手を決める |

## 決まり

1. **答えを付けない。** はい・いいえを、材料にも会話にも書かない。「この項目は満たしている」「できている」とも言わない。材料のファイルに答えの欄は無く、足すとプログラムが止まる
2. **読むだけ。** 使う道具は `read_personal_cypher` と `read_quote` だけ。`submit_proposal` を呼ばない。見立ての案を書き込みの案にしない（**DB に入れない**）。職員が「これを記録に残したい」と言ったら、`narrative-extractor` を使うよう伝える
3. **名前を書かない。** 本人は仮名（`displayCode`）。人は「母（PER-…）」のように、続柄と人の ID で書く。機関は種類と機関の ID で書く。電話・住所・生年月日を書かない（照会口からは返らない。会話で聞いた名前も書かない）
4. **記録にあることだけを「記録から分かること」に書く。** 一件は一つか二つの短い文。根拠の記録があれば、その行の `recordId`・`certainty`・`informantKind`・`heardOn`・`kind`・`provided`・`told` を、照会の結果から**そのまま**写して添える（確度を言い換えない。格上げしない）。未確定のものは文に「未確定」と書く
5. **材料が無い項目は、書かない。** プログラムが「記録からは分からない」と出す。無理に埋めない。「記録が無い」ことと「無いと確かめた」ことを混ぜない：0 件は、照会 2 の `confirmed` が真のときだけ「確認済み（0 件）」、偽なら「未確認」と書く
6. **見立ては、別の欄に分ける。** 記録から言えることを越える読み（だれに集まっている、次に確かめたいこと）は、`view` に書く。「記録者の見立て（案）」の欄に出る。事実の文に混ぜない
7. **失効した禁忌は、今の禁忌として書かない。**「失効（日付）」と分けて出る（プログラムが分ける）
8. 27 項目のうち、項目の多く（とくに 3 章・6 章・7 章）は、記録からは分からないのがふつう。それでよい。分からない項目が多いことを、職員に一言伝える

## 手順

1. 職員に本人の仮名を復唱して確かめる
2. 下の照会 1・2 を流し、返った行を**そのまま**（項目を足さず、削らず）材料の `ngActions`・`reviews` に入れる
3. ほかの材料を読む。`neo4j-support-db` の照会 3〜7・10・12（推奨ケア、特性・願い・生活の歴史、支える人、関わっている機関・後見、手帳、支援記録、根拠の記録）と、`resilience-checker` の照会 2（親の役割と代わりの担い手）を、そのスキルの書き方で流す。`truncated` が真なら、切れていることを職員に伝える
4. 項目ごとに材料を当てる（下の「項目と材料の目安」）。材料のファイル（JSON）を作る
5. 職員（または管理者）が、端末で HTML を作る：`uv run python scripts/support_circle.py --input 材料.json --out 出力.html`。止まったら、出た理由のとおりに材料を直す（理由に文の中身は出ない）
6. `html-to-pdf` で PDF にする。ファイルを外のサービスに上げない
7. 職員に、材料のある項目の数、分からない項目の数、未確定のものを材料にした項目を伝える。答えは職員が書く、と添える

## 材料のファイルの形

```text
{"displayCode": "C-7K3M9Q",
 "ngActions": [ 照会 1 の行 ],
 "reviews":   [ 照会 2 の行 ],
 "items": {
   "1-1": {"known": [{"text": "キーパーソンは母（PER-…。順位 1）。",
                      "evidence": {"recordId": "REC-…", "certainty": "Hearsay", "informantKind": "Family",
                                   "heardOn": "2026-12-01", "kind": "Interview", "provided": false, "told": false}}],
           "view": "お金と医療は母に集まっている。住まいの場面の受け手を、次の会議で確かめたい。"}
 }}
```

- 項目の番号は「章-順」。`1-1`〜`1-3`、`2-1`〜`2-4`、`3-1`〜`3-3`、`4-1`〜`4-4`、`5-1`〜`5-4`、`6-1`〜`6-4`、`7-1`〜`7-5`（27 項目）
- 項目に書けるのは `known`（一覧）と `view`（一つの文章）だけ。一件に書けるのは `text` と `evidence` だけ
- 書かなかった項目は「記録からは分からない」で出る

## 照会

### 1. 禁忌（`neo4j-support-db` の照会 2 と同じ文）

```cypher
MATCH (c:Client {displayCode: $code})-[:MUST_AVOID]->(n:NgAction)
WHERE n.status IN ['Active', 'Pending']
WITH n, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (n)-[:EVIDENCED_BY]->(r:Record) WHERE r.status IN ['Active', 'Pending']
OPTIONAL MATCH (x:Record)-[k:CONTRADICTS]->(n) WHERE k.resolvedAt IS NULL AND x.status IN ['Active', 'Pending']
OPTIONAL MATCH (n)-[:IN_CONTEXT]->(cd:Condition)
WITH n, today, r, k, cd, EXISTS { (r)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (r)-[:TOLD_BY]->(:Person) } AS told
RETURN n.ngActionId AS id, n.action AS action, n.riskLevel AS riskLevel, n.reason AS reason, n.status AS status,
       n.validTo AS validTo, n.validTo IS NOT NULL AND n.validTo < today AS expired,
       collect(DISTINCT {recordId: r.recordId, certainty: r.certainty, informantKind: r.informantKind, heardOn: r.heardOn,
                         kind: r.kind, provided: provided, told: told}) AS evidence,
       count(DISTINCT k) AS openContradictions, collect(DISTINCT cd.name) AS conditions
ORDER BY expired, CASE n.riskLevel WHEN 'LifeThreatening' THEN 0 WHEN 'Panic' THEN 1 ELSE 2 END, n.ngActionId
```

### 2. 確認の状況と、取り消した数（`neo4j-support-db` の照会 9 と同じ文）

```cypher
MATCH (c:Client {displayCode: $code})
UNWIND ['NgAction', 'CarePreference', 'KeyPerson', 'Guardianship', 'Certificate', 'CareRole'] AS domain
OPTIONAL MATCH (v:Review {domain: domain})-[:ABOUT]->(c) WHERE v.status IN ['Active', 'Pending']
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

`confirmed` が真の領域だけ、0 件のときに「確認済み（0 件）」と言える。時刻を自分で比べない。取り消したものの中身は出さない（数だけ）。この照会は、照会 1 と分けて流す。

## 項目と材料の目安

| 章 | 材料になりやすい記録 |
|---|---|
| 1 章（受け手がいるか） | キーパーソン・家族（続柄と順位）、関わっている機関、親の役割の担い手。場面（住まい・お金・医療・仕事と日中・余暇・移動）ごとに、記録のある場面と無い場面を分けて書く |
| 2 章（一人に集まっていないか） | 親の担ってきた役割と、代わりの担い手（`resilience-checker`）。役割が未確認なら、そう書く |
| 3 章（だれが集めた人か） | 本人の話（確度が「本人の話」の記録）、本人の願い、近隣・知人が情報源の記録 |
| 4 章（決定の場への到達） | 後見・任意後見・任意代理の関わり、支援記録のうち契約・受診・お金・住まいの場面 |
| 5 章（輪の中の情報） | 推奨ケア、特性、禁忌。根拠の記録の情報源と聞いた日（古さ）。失効したもの |
| 6 章（交代できるか）・7 章（更新） | 記録からは分からないことが多い。支援記録の日付の新しさ、確認の状況だけが材料になる |

目安であって、決まりではない。どの記録をどの項目に当てるかは、記録を読んで決める。迷うものは、当てずに「記録者の見立て（案）」に「この記録は、この項目の材料になるかもしれない」と書く。

## 関連スキル

- `neo4j-support-db`（照会）・`resilience-checker`（親の役割）・`html-to-pdf`（PDF）・`narrative-extractor`（記録に残すとき）
