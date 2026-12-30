# doctor.sh を Mac と Linux の両方で動くようにした（2026-12-30）

## 変えたこと（scripts/doctor.sh のみ。試験の期待値は変えていない）
1. 権限の取得 5 か所：`stat -c %a` を先に試し、失敗したら `stat -f %Lp`（Linux で `stat -f` は別の意味になり、成功したように見えて誤った値を返すため、順を入れ替えた）。
2. 30 日を過ぎた音声の数え方：`find -E` をやめ、`find` の結果を `grep -E` で絞って数える。拡張子とファイル名（64 桁の 16 進＋音声の拡張子）の条件は同じ。

## 確かめたこと（Linux・クラウド）
- 直す前：tests/test_doctor.py が 21 件落ちた。
- 直した後：`uv run pytest -q` は 1606 passed・落ち 0。`scripts/check_drift.py` はずれ 0 件。

## 未確認
- Mac での実行（BSD の stat・find での動作）。Mac での確認が要る。
