<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1：オープンソース AI コンパニオン＆デスクトップアシスタント（モジュラー式 Live2D・衣装システム）" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <strong>日本語</strong> &middot;
  <a href="README.zh-CN.md">简体中文</a> &middot;
  <a href="README.ko.md">한국어</a> &middot;
  <a href="README.ms.md">Bahasa Melayu</a> &middot;
  <a href="README.es.md">Español</a> &middot;
  <a href="README.pt-BR.md">Português (BR)</a> &middot;
  <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/ja/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: オープンソース AI コンパニオン＆デスクトップアシスタント（Steins;Gate 0）

> **Windows・macOS・Linux 対応の無料オープンソース AI コンパニオン＆デスクトップアシスタント。** 会話や相談、PDF 読解、Web 検索、YouTube の同時視聴から日々の息抜きまで、あなたを本当に覚えている表現豊かな Live2D AI と過ごせます。

世の中のコンパニオンアプリの多くは、静止画に浅い記憶と月額課金を付けただけの簡易ロールプレイラッパーにすぎません。**Amadeus-L** は既存のコンパニオンアプリやチャットアプリを日々の実用性と深みで超えるべく設計されており、無料かつプライベートにあなたの手元で動きます。

性格と口調は『*Steins;Gate 0*』の原作ビジュアルノベルから忠実に再構築（牧瀬紅莉栖とは異なる独立した存在）。アニメを知らなくてもそのまま楽しめる、知的で機転の利くデスクトップ AI です。開発者自身が毎日使い込みながら改良しています。

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Amadeus-L モジュラー式 Live2D 衣装システム：Holly in Merlot、前閉じ白衣、前開き白衣、茶色ジャケット" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="v3.7.1 クリスマス衣装 Holly in Merlot の Live2D と日英バイリンガル会話、彼女の本音" /><br />
      <sub><strong>Live2D と彼女の本音</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="前開き白衣とクイック／長押しタッチメニュー、自然な反応" /><br />
      <sub><strong>タッチメニューと自然な反応</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="茶色ジャケットでの YouTube Watch Memory、PDF 読解、出典表示" /><br />
      <sub><strong>YouTube Watch Memory と資料デスク</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>クイックインストール (Windows &middot; macOS &middot; Linux)</h2></summary>

1つのインストーラーで Live2D 画面、GPT-SoVITS 音声、独自ローカル記憶エンジン、YouTube 視聴用 `yt-dlp`、任意の内蔵オフライン AI（`llama.cpp`）を1つのフォルダ内に自動構築します。

### Windows (10 / 11)

[**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat) をダウンロードしてダブルクリックするか、PowerShell に以下を貼り付けて実行してください。

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon & Intel / `sudo` 不要)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 & Debian 12 / `sudo` 不要)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**導入のヒント:**
- **Windows SmartScreen / ウイルス対策:** `Install Amadeus.bat` で警告が出た場合は **詳細情報 → 実行** を選ぶか、上の PowerShell コマンドを使用してください。
- **インストール先フォルダの指定:** PowerShell コマンドに `-InstallDir "D:\Amadeus"` を追加できます。
- **起動と更新:** `start_windows.bat`（macOS は `start_macos.command`、Linux は `start_linux.sh`）で起動。更新は **設定 → システム** または `Update Amadeus.bat` から行えます（ローカル編集ファイルは `my-edits` に自動退避されます）。
- **クラウド／自前サーバー接続:** **設定 → 接続** でプロバイダーやサーバーを選び、**テスト** を押して保存するだけです。
- **バージョン固定や手動導入:** 各 [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases) にバージョン固定インストーラーがあります。手動手順は [docs/manual-installation.md](../manual-installation.md) をご覧ください。

</details>

## Amadeus-L の概要（スペック一覧）

| 項目 | 内容 |
|---|---|
| **カテゴリ** | オープンソース AI コンパニオン＆デスクトップアシスタント（『Steins;Gate 0』アマデウス、未視聴でも利用可） |
| **対応 OS** | Windows 10/11、macOS（Apple Silicon / Intel）、Linux（Ubuntu 22.04/24.04、Debian 12） |
| **オフライン内蔵 AI** | `llama.cpp` 内蔵 Gemma 4（6 GB+ GPU または 16 GB+ Apple Silicon）、Ollama・LM Studio・vLLM・Basalt・Strata 対応 |
| **クラウド接続** | Google Gemini / Vertex AI（ネイティブ API）、OpenRouter、OpenAI、ChatGPT Plus/Pro サインイン、DeepSeek、Groq |
| **記憶エンジン** | 独自12層ローカル記憶 + カスタムハイブリッド意味想起 + 任意のローカルファイル照合（[詳しく見る](https://cmh95209.github.io/Amadeus-L/memory/)） |
| **アバター＆音声** | モジュラー式 Live2D（4衣装・34+ 音声連動モーション）+ GPT-SoVITS ローカル音声5言語・表示17言語 |
| **日常ツール** | YouTube Watch Memory、PDF・Word・写真・動画デスク、月別ギャラリー、意味検索、出典付き Web 検索＆天気 |
| **プライバシー＆ライセンス** | 100% ローカル SQLite 保存（Tailscale でスマホから安全接続可）、GNU AGPL-3.0 で無料公開 |

## なぜ Amadeus-L は一般的なコンパニオンやチャットアプリを超えるのか

- **独自設計の12層ローカル記憶＆埋め込みエンジン:** 既製 RAG の薄いラッパーではなく、毎日続く長期対話のために専用構築しています。カスタムのローカル埋め込みパイプラインが全タブ横断のハイブリッド想起（語句＋意味）、多言語チャット検索、ファイル検索、返答時の感情シグナルを駆動。さらにバックグラウンドの継続要約、時間経過で減衰する短期の気分・感情、あなたへの気がかり、言及した過去ファイルを照合する任意のローカル判定モデルまで、キャッシュ効率を意識したプロンプト構造で統合しています。
- **モジュラー式 Live2D アバター＆衣装システム:** 切り替え可能な Live2D モデルと4着の衣装（v3.7.1 クリスマス衣装 **Holly in Merlot**（帽子のポンポンをタップすると揺れて反応）、前開き白衣、前閉じ白衣、茶色ジャケット）に対応。設定で着替えさせると、彼女自身が服装に気づいて自然にコメントします。2種のライティング、赤面調整、任意 8K テクスチャ、音声と同期する34種以上のアニメーション、直接タッチとクイック／長押しタッチメニューを搭載。別モデルやクラシック Live2D も設定からいつでも選択できます。
- **汎用チャットアプリに匹敵するデスク機能:** YouTube リンクを貼れば内容を視聴し、Watch Memory にメモを残して会話中ずっと参照可能。写真・PDF・Word・動画をデスクに置いて議論でき、月別ギャラリー、全チャットの語句／意味検索、グループとアーカイブ整理、検索理由と参照元を明示するリアルタイム Web 検索、天気確認まで備えています。
- **彼女自身のふとした本音 ＆ モデル推論の表示:** 返答ごとに彼女の短い本音がよぎります。あなたに見せるか秘密にするかは彼女自身の判断（秘密の本音を尋ねても断られることがあります）。また、ChatGPT サインイン時の推論レベルを含め、AI モデルの推論過程表示も切り替え可能です。
- **5言語のリアルな音声、17言語の画面表示:** まず自然な日本語で話し言葉を考え、同じターン内であなたの表示言語へ翻訳します。GPT-SoVITS がローカルで日本語（標準）・英語・北京語・広東語・韓国語の音声を生成します。
- **完全オフラインの内蔵 AI から最先端クラウドまで:** 内蔵 Gemma 4 をワンクリックでオフライン実行（`llama.cpp`、VRAM 6 GB 以上の GPU または Apple Silicon 16 GB 以上、設定からコンテキスト幅も調整可能）。Ollama、LM Studio、Basalt、Strata、vLLM、Google Gemini、Vertex AI、OpenRouter、OpenAI、DeepSeek、Groq、ChatGPT Plus/Pro サインインにも接続でき、接続ごとに個別モデルとプロンプト上限を記憶します。
- **完全プライベート＆思い通りに制御:** 会話・記憶・メディアはすべてあなたの PC 内に保存。Tailscale によるスマホからの安全なリモートアクセス、セッション単位での音声・記憶・モデルの読み込み／解放、堅牢なワンクリック更新を備えています。

## 会話と音声の仕組み

アマデウスは「口に出す言葉」と「画面に読む言葉」を分けて処理します。どの言語で話しかけても、まず自然な日本語で発話内容を作るため声質と記憶の一貫性が崩れず、同時にあなたの表示言語へ翻訳されます。

```text
あなたのメッセージ --> LLM --> 自然な日本語 --> GPT-SoVITS --> 音声 (JA / EN / ZH / YUE / KO)
                           \-> 表示言語     --> WebUI (17言語)
```

## 今後の予定

すべてのリリースは 6 GB ローカル GPU とクラウドモデルの両方でテストしています。詳細な履歴は [docs/latest-features.md](../latest-features.md) と [docs/changelog.md](../changelog.md) をご覧ください。

- **チャット外での内面生活:** プライベート日記と定期ハートビートにより、画面を閉じている間も彼女の時間が進みます。
- **さらに生き生きとしたアバター:** より豊かな Live2D モーションと自然な演出制御。
- **共有デスク＆画面認識:** 複数チャット間の連携強化と、常に手前に置けるデスクトップコンパニオンモード。
- **スマホ＆AR グラス:** 専用スマホアプリおよび Rokid AR グラス対応（試作進行中）。
- **より強力な Web・エージェント機能:** キャラクター性を損なわず実用的な Web 読解と作業支援を拡張。

## ドキュメントとライセンス

| ガイド | 内容 |
|---|---|
| [docs/latest-features.md](../latest-features.md) | v3.7.1 までの全機能一覧 |
| [docs/using-amadeus.md](../using-amadeus.md) | 日常操作、衣装、タッチメニュー、デスク機能の使い方 |
| [docs/manual-installation.md](../manual-installation.md) | 手動セットアップとトラブル解決 |
| [docs/remote-access.md](../remote-access.md) | Tailscale を使ったスマホからのプライベート接続 |
| [docs/long-term-memory.md](../long-term-memory.md) | ローカル長期記憶と想起システムの仕組み |
| [docs/architecture.md](../architecture.md) | コード構成、サービス、ポート一覧 |
| [docs/common-issues.md](../common-issues.md) | GPU・音声・ローカルサーバーのよくある問題 |
| [docs/changelog.md](../changelog.md) | バージョン別の変更履歴 |
| [Steins;Gate 0 アマデウス解説](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | 『Steins;Gate 0』におけるアマデウスと牧瀬紅莉栖の違い、Amadeus-L での再現方法 |
| [他プロジェクトとの比較](https://cmh95209.github.io/Amadeus-L/compare/) | 他の Steins;Gate Amadeus GitHub プロジェクトや Open-LLM-VTuber・SillyTavern・Jan との違い |
| [長期ローカル記憶](https://cmh95209.github.io/Amadeus-L/memory/) | 長期間の会話、共有資料、YouTube 視聴記録、育まれる信頼関係を PC 内で完結して覚える理由 |
| [動作環境・セットアップガイド](https://cmh95209.github.io/Amadeus-L/guide/) | GPU/RAM 要件、オフライン／クラウド設定と導入手順 |

**ライセンス:** Amadeus-L は Live2D Cubism SDK 向けの第7条例外条項を伴う [GNU AGPL-3.0-or-later](../../LICENSE) ライセンスのフリー＆オープンソースソフトウェアです（詳細は [NOTICE](../../NOTICE) および [docs/license.md](../license.md) を参照）。reflectors02 氏によるオリジナル Amadeus プロジェクトの独立した継続開発版です。『*Steins;Gate*』および『*Steins;Gate 0*』のキャラクター知的財産権は MAGES. Inc. および各権利者に帰属し、個人・非商用ファン用途に限定されます。
