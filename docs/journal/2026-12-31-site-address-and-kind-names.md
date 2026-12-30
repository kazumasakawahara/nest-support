# 2026-12-31　所在地に拠点の住所を出す・種類を日本語にする

ブランチ `claude/project-thread-5qoxhx`（push 済み・PR は河原さんが作る）。台帳 G-135。前の記録は `docs/journal/2026-12-30-L-u-address-and-names.md`。

## Mac での結果（河原さん）

- 8e990da：DB を使う試験を含む 2097 passed・2 failed。`check_drift.py` はずれ 0 件。
- 実際の資源の側で、見分けられない機関は 1005 件から 0 件になった。
- 落ちた 2 件は、どちらも試験の期待値が古かった。コードの誤りではない。
- 機関の住所が無い 4247 件のうち、拠点の住所が 1 つ 4007、2 つ 207、3 つ 21、無し 12。市・町・村の字が無い拠点の住所 236。

## 直したこと（試験を先に書いた。DB を使わない試験で 18 件が落ちた）

1. **落ちた試験 2 件**
   - `tests/test_gate_approve_live.py`：関わりの中身の機関に、所在地と見分ける情報を期待するようにした。
   - `tests/test_org_candidates_address_live.py`：今の決まりに書き直した。名前が同じ機関の組を実際の資源の側から取り、候補の「選べる・選べない」が、全件で数えた結果と合うことを確かめる。名前と所在地が同じで見分ける情報が違う機関が選べることも数える。該当が無ければ省略せずに落ちる。
   - このファイルの確かめは、全部、件数を比べる形に直した。落ちても機関の名前や番号は出ない。
2. **ほかの DB を使う試験の古い期待値**：`NEST_LIVE_DB` を使う試験を全部読んだ。機関の所在地・見分ける情報・関わりの中身を期待しているのは、上の 2 件と `tests/test_org_link_live.py`・`tests/test_provider_choice_live.py` だけ。後の 2 本は、候補から受け取った値をそのまま渡す形か、表に無い種類（架空の値）を使っているので、直すところは無かった。
3. **所在地の表示**（`nest/org_candidates.py` の `location`。ここ一か所で作る）
   - 機関の住所があれば、その住所。
   - 無ければ、有効なサービスの拠点の住所。「拠点の住所 A、B」と書く。表記の揺れ（全角と半角、空白、数字をつなぐ横線）をそろえて重複を除き、文字の順で全部を並べる。
   - どちらも無ければ、区域の名前と「住所の登録なし」。
   - 住所に市・町・村の字が無いときは、区域の名前を前に付ける。
   - 候補、可否の画面（道具の引数）、未確定の一覧、show、承認と差し戻しの出力、手元の道具（`scripts/pseudonymize.py`）が、同じ関数を通る。これを試験で固定した（`tests/test_org_location.py`）。
4. **種類の表示名**：見分ける情報の「種類」を日本語にした。表に無い値は、止めずに元の値のまま出す。対応表は `nest/org_candidates.py` の `KIND_NAMES` だけに置いた。

## 種類の対応表（37 個）

| 資源の側の値 | 表示名 |
|---|---|
| `ChildGuidanceCenter` | 児童相談所 |
| `ChildFamilyCenter` | こども家庭センター |
| `ElderlyDivision` | 高齢福祉の担当課 |
| `CareInsuranceDivision` | 介護保険の担当課 |
| `GuardianshipCenter` | 成年後見センター（中核機関） |
| `CommunityGeneralSupportCenter` | 地域包括支援センター |
| `DisabilityDivision` | 障害福祉の担当課 |
| `DisabilityServiceSupervision` | 障害福祉サービス事業者の指定・指導の担当 |
| `BasicConsultationCenter` | 基幹相談支援センター |
| `DisabilityConsultationOffice` | 相談支援事業所 |
| `DisabilityServiceOffice` | 障害福祉サービス事業所 |
| `MentalHealthDesk` | 精神保健の窓口 |
| `WelfareOffice` | 福祉事務所 |
| `HardshipSupportDesk` | 生活困窮者自立相談支援機関 |
| `School` | 学校 |
| `Nursery` | 保育所 |
| `CareManagementOffice` | 居宅介護支援事業所 |
| `CareServiceOffice` | 介護サービス事業所 |
| `TaxOffice` | 市税事務所 |
| `SocialWelfareCouncil` | 社会福祉協議会 |
| `ChildWelfareFacility` | 児童福祉施設 |
| `PensionOffice` | 年金事務所 |
| `NationalPensionDesk` | 国民年金の窓口 |
| `NationalHealthInsuranceDesk` | 国民健康保険の窓口 |
| `LateElderlyMedicalDesk` | 後期高齢者医療の窓口 |
| `MedicalSubsidyDesk` | 医療費助成の窓口 |
| `ChildcareDesk` | 保育・幼稚園の窓口 |
| `SingleParentDesk` | ひとり親の窓口 |
| `HealthCenter` | 保健センター |
| `PublicHealthCenter` | 保健所 |
| `MunicipalTaxDesk` | 市区町村の税務の窓口 |
| `ConsumerAffairsCenter` | 消費生活センター |
| `LegalSupportCenter` | 法テラス |
| `BoardOfEducation` | 教育委員会 |
| `HousingDesk` | 住宅の担当 |
| `DomesticViolenceCenter` | 配偶者暴力相談支援センター |
| `RehabilitationCounselingCenter` | 更生相談所 |

使われている 18 個がどれかは、クラウドから DB を見られないので分からない。資源の側の正典にある値を全部載せた。

## Claude が決めたこと（台帳 G-135 の (a)〜(f)。可否をください）

- 「一丁目」と「1-」のような書き方の違いはそろえない。別の住所として並ぶ。
- 「市・町・村の名前が無い」は、住所に市・町・村の字が一つも無いことで判定する。「大手町」のような町名がある住所には、区域の名前が付かない。
- 区域の名前の終わりと住所の始まりが重なるときは、二度書かない。
- 候補の `kind` の欄は元の値のまま。日本語になるのは、見分ける情報の文の中。

## 流した試験・流していない試験

- 流した：`uv run pytest -q` 1920 passed、190 skipped、落ち 0。`check_drift.py` ずれ 0 件。
- 流していない：DB を使う試験の全部。直した 2 件（`tests/test_gate_approve_live.py`・`tests/test_org_candidates_address_live.py`）も、クラウドでは流せない。Claude Desktop での通しも行っていない。
- 正典と tsunagu-net は変えていない。

## 次

D-1 と E-2 は、このブランチがマージされた後に、それぞれ別のブランチで始める。
