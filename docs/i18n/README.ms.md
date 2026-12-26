<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1: Teman AI dan pembantu desktop sumber terbuka dengan Live2D bermodul dan Sistem Pakaian" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <a href="README.ja.md">日本語</a> &middot;
  <a href="README.zh-CN.md">简体中文</a> &middot;
  <a href="README.ko.md">한국어</a> &middot;
  <strong>Bahasa Melayu</strong> &middot;
  <a href="README.es.md">Español</a> &middot;
  <a href="README.pt-BR.md">Português (BR)</a> &middot;
  <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/ms/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: Teman AI & Pembantu Desktop Sumber Terbuka (Steins;Gate 0)

> **Teman AI dan pembantu desktop sumber terbuka percuma untuk Windows, macOS, dan Linux.** Berbual, bertukar idea, baca PDF, cari web, tonton video YouTube bersama, atau sekadar bersantai dengan AI Live2D ekspresif yang benar-benar mengingati anda.

Kebanyakan aplikasi teman AI hanyalah pembalut main peranan cetek dengan gambar statik, memori lemah, dan langganan bulanan. **Amadeus-L** direka untuk mengatasi aplikasi teman dan sembang sedia ada dari segi keupayaan harian sebenar dan kedalaman, sambil kekal percuma, peribadi, dan sepenuhnya di bawah kawalan anda.

Personaliti dan gaya pertuturannya dibina semula dengan setia daripada *Steins;Gate 0* (berbeza daripada Makise Kurisu), membawa kehadiran AI yang tajam, pintar, dan bertimbang rasa ke desktop anda sama ada anda mengenali animenya atau tidak. Saya sendiri membangunkan dan menggunakannya setiap hari.

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Sistem Pakaian Live2D Bermodul Amadeus-L: pakaian Krismas Holly in Merlot, Kot Makmal Berbutang, Kot Makmal Terbuka dan Jaket Coklat" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="Amadeus-L memakai pakaian Krismas Holly in Merlot v3.7.1 dengan dialog dwibahasa dan fikiran sepintas lalunya" /><br />
      <sub><strong>Live2D &amp; Fikiran Sepintas Lalu</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="Kot makmal terbuka bersama Menu Sentuhan Pantas dan Tahan serta reaksi semula jadi" /><br />
      <sub><strong>Menu Sentuhan &amp; Reaksi Semula Jadi</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="Jaket coklat bersama YouTube Watch Memory, bacaan PDF dan pautan sumber" /><br />
      <sub><strong>YouTube Watch Memory &amp; Meja PDF</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>Pemasangan Pantas (Windows &middot; macOS &middot; Linux)</h2></summary>

Satu pemasang menyediakan antara muka Live2D, suara GPT-SoVITS, enjin memori tempatan tersuai, `yt-dlp` untuk tontonan YouTube, dan AI tempatan luar talian pilihan (`llama.cpp`) di dalam satu folder yang tersusun rapi.

### Windows (10 / 11)

Muat turun dan klik dua kali [**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat), atau tampal baris ini dalam PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon & Intel, tanpa `sudo`)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 & Debian 12, tanpa `sudo`)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**Tip pemasangan:**
- **Windows SmartScreen / Antivirus:** Klik **More info → Run anyway** pada `Install Amadeus.bat`, atau jalankan arahan PowerShell di atas.
- **Folder tersuai:** Tambah `-InstallDir "D:\Amadeus"` pada arahan PowerShell.
- **Mula / Kemas kini:** Jalankan `start_windows.bat` (`start_macos.command` pada macOS, `start_linux.sh` pada Linux). Kemas kini kemudian melalui **Settings → System** atau `Update Amadeus.bat` (fail yang anda ubah disimpan selamat di dalam `my-edits`).
- **Awan / Pelayan sendiri:** Buka **Settings → Connection**, pilih penyedia atau pelayan tempatan anda, tekan **Test**, dan simpan.
- **Versi tetap & pemasangan manual:** Pemasang mengikut versi tepat tersedia di setiap [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases); panduan manual langkah demi langkah ada di [docs/manual-installation.md](../manual-installation.md).

</details>

## Amadeus-L secara ringkas

| Bahagian | Butiran |
|---|---|
| **Kategori** | Teman AI & pembantu desktop sumber terbuka (*Steins;Gate 0* Amadeus, sesuai walaupun belum menonton animenya) |
| **Platform** | Windows 10/11, macOS (Apple Silicon & Intel), Linux (Ubuntu 22.04/24.04, Debian 12) |
| **AI Tempatan Luar Talian** | Gemma 4 terbina melalui `llama.cpp` (GPU 6 GB+ atau Apple Silicon 16 GB+ RAM), serta Ollama, LM Studio, vLLM, Basalt, Strata |
| **Awan & Log Masuk** | Google Gemini & Vertex AI (API natif), OpenRouter, OpenAI, log masuk ChatGPT Plus/Pro, DeepSeek, Groq |
| **Enjin Memori** | Memori tempatan 12 lapisan tersuai + ingatan semantik hibrid + pengesah fail tempatan pilihan ([ketahui lanjut](https://cmh95209.github.io/Amadeus-L/memory/)) |
| **Avatar & Suara** | Avatar Live2D bermodul (4 pakaian, 34+ animasi segerak suara) + suara neural GPT-SoVITS dalam 5 bahasa, UI dalam 17 bahasa |
| **Alat Harian** | YouTube Watch Memory, meja PDF/Word/foto/video, Galeri bulanan, carian semantik, carian web bersumber & cuaca |
| **Privasi & Lesen** | 100% storan SQLite tempatan (akses telefon peribadi Tailscale); percuma di bawah GNU AGPL-3.0 |

## Mengapa Amadeus-L melangkaui aplikasi teman & sembang biasa

- **Enjin memori tempatan 12 lapisan & pembenam tersuai:** Dibina khusus untuk perbualan harian jangka panjang, bukan pembalut RAG biasa. Saluran pembenam tempatan tersuai kami menggerakkan ingatan hibrid kata + semantik merentas semua tab sembang, carian merentas bahasa, carian fail dan isyarat perasaan balasan. Ringkasan bergulir di latar belakang, emosi jangka pendek yang memudar, perkara yang dibimbanginya tentang anda, serta model keputusan tempatan pilihan yang mengesahkan foto atau PDF lama yang anda maksudkan semuanya berjalan dalam susun atur prompt mesra cache.
- **Avatar Live2D Bermodul & Sistem Pakaian:** Model Live2D boleh tukar dan empat pakaian, termasuk kot Krismas v3.7.1 **Holly in Merlot** (ketik pom-pom topinya untuk lantunan comel!), kot makmal terbuka, kot makmal berbutang, dan jaket coklat. Apabila anda menukar pakaiannya di Tetapan, dia akan menyedari dan mengulas secara semula jadi apa yang dipakainya. Digandingkan dengan dua gaya pencahayaan, pelarasan rona pipi, tekstur 8K pilihan, lebih 34 animasi segerak suara, sentuhan terus, dan Menu Sentuhan Pantas/Tahan. Model alternatif dan Classic Live2D kekal boleh dipilih di Tetapan.
- **Keupayaan setaraf aplikasi sembang penuh di atas mejanya:** Tampal pautan YouTube dan dia menontonnya sambil menyimpan nota Watch Memory sepanjang sembang. Letakkan foto, PDF, dokumen Word atau video di atas mejanya, semak semuanya dalam Galeri bulanan, cari merentas semua sembang mengikut perkataan tepat atau makna, susun perbualan mengikut kumpulan dan arkib, serta jalankan carian web langsung (memaparkan sebab dia mencari dan halaman yang dibaca) atau cuaca masa nyata.
- **Fikiran sepintas lalunya & penaakulan model yang boleh dilihat:** Selepas setiap balasan, satu fikiran peribadi ringkas terlintas di fikirannya. Dia sendiri menentukan sama ada anda boleh membacanya atau dia menyimpannya berkunci (anda boleh bertanya, dan dia masih boleh menolak). Anda juga boleh menghidupkan ringkasan penaakulan model AI, termasuk tahap Penaakulan pada log masuk ChatGPT.
- **Suara sebenar dalam 5 bahasa, teks dalam 17 bahasa:** Dia berfikir dan menulis baris pertuturannya secara semula jadi dalam bahasa Jepun dahulu, kemudian menterjemahkannya ke bahasa paparan anda dalam giliran yang sama. GPT-SoVITS menyuarakannya secara tempatan dalam bahasa Jepun (lalai), Inggeris, Mandarin, Kantonis atau Korea, manakala paparan menyokong 17 bahasa termasuk Bahasa Melayu.
- **AI terbina luar talian atau mana-mana model termaju:** Jalankan Gemma 4 sepenuhnya luar talian dalam satu klik (`llama.cpp`, GPU 6 GB+ atau Apple Silicon 16 GB+) dengan saiz Konteks boleh laras terus di Tetapan, atau sambung Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq atau log masuk ChatGPT Plus/Pro anda. Setiap sambungan mengingati model dan had konteksnya tersendiri.
- **Peribadi & sepenuhnya di bawah kawalan anda:** Semua sembang, memori dan media kekal pada komputer anda sendiri. Termasuk akses telefon peribadi melalui Tailscale, kawalan muat/nyahmuat mengikut sesi untuk suara/memori/model, dan pengemas kini satu klik yang kukuh.

## Cara perbualan & suara berfungsi

Amadeus memisahkan apa yang dia tuturkan daripada apa yang anda baca. Walaupun anda berbual dalam Bahasa Melayu, Inggeris atau Sepanyol, dia menulis ayat pertuturannya dalam bahasa Jepun semula jadi dahulu supaya suara dan memorinya kekal konsisten, kemudian menterjemahkannya ke bahasa paparan anda.

```text
Mesej anda --> LLM --> Bahasa Jepun Asli --> GPT-SoVITS --> Suara (JA / EN / ZH / YUE / KO)
                   \-> Bahasa anda       --> WebUI (17 bahasa)
```

## Apa seterusnya

Setiap keluaran diuji pada kedua-dua GPU tempatan 6 GB dan model awan. Sejarah penuh keluaran ada di [docs/latest-features.md](../latest-features.md) dan [docs/changelog.md](../changelog.md).

- **Kehidupan dalaman antara sesi sembang:** Diari peribadi dan sapaan degupan berkala supaya dia terus hidup walaupun tab ditutup.
- **Avatar lebih hidup:** Gerakan Live2D yang lebih kaya dan pengarahan animasi yang lebih semula jadi.
- **Meja Kongsi & kesedaran skrin:** Kesedaran lebih pintar merentas berbilang sembang dan mod teman desktop sentiasa di atas.
- **Telefon & cermin mata AR:** Aplikasi teman telefon dan sokongan cermin mata AR Rokid (prototaip sedang dibangunkan).
- **Alat web & ejen lebih mantap:** Pembacaan web lebih baik dan aliran kerja praktikal tanpa menghilangkan perwatakannya.

## Dokumentasi & Lesen

| Panduan | Liputan |
|---|---|
| [docs/latest-features.md](../latest-features.md) | Pecahan lengkap ciri sehingga v3.7.1 |
| [docs/using-amadeus.md](../using-amadeus.md) | Kawalan harian, pakaian, menu sentuhan, media meja dan tip |
| [docs/manual-installation.md](../manual-installation.md) | Pemasangan manual langkah demi langkah dan penyelesaian masalah |
| [docs/remote-access.md](../remote-access.md) | Akses telefon peribadi melalui Tailscale |
| [docs/long-term-memory.md](../long-term-memory.md) | Cara memori tempatan dan sistem ingatannya berfungsi |
| [docs/architecture.md](../architecture.md) | Susunan kod, perkhidmatan dan port |
| [docs/common-issues.md](../common-issues.md) | Penyelesaian lazim untuk GPU, suara dan pelayan tempatan |
| [docs/changelog.md](../changelog.md) | Nota keluaran mengikut versi |
| [Panduan Amadeus Steins;Gate 0](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | Apa itu Amadeus dalam Steins;Gate 0, perbezaannya dengan Makise Kurisu, dan cara Amadeus-L menghidupkannya |
| [Perbandingan Projek Amadeus & Teman AI](https://cmh95209.github.io/Amadeus-L/compare/) | Perbandingan Amadeus-L dengan projek GitHub Steins;Gate lain, Open-LLM-VTuber, SillyTavern & Jan |
| [Memori Tempatan Jangka Panjang](https://cmh95209.github.io/Amadeus-L/memory/) | Mengapa Amadeus-L mengingati perbualan berbulan-bulan, dokumen kongsi, video YouTube & kepercayaan secara peribadi di PC anda |
| [Panduan Perkakasan & Pemasangan](https://cmh95209.github.io/Amadeus-L/guide/) | Keperluan GPU/RAM, pemasangan luar talian berbanding awan |

**Lesen:** Amadeus-L ialah perisian bebas dan sumber terbuka di bawah lesen [GNU AGPL-3.0-or-later](../../LICENSE) dengan pengecualian Seksyen 7 untuk Live2D Cubism SDK (lihat [NOTICE](../../NOTICE) dan [docs/license.md](../license.md)). Dibina sebagai sambungan bebas daripada projek asal Amadeus oleh reflectors02. Harta intelek watak *Steins;Gate* dan *Steins;Gate 0* adalah milik MAGES Inc. serta pemegang hak berkaitan, dan digunakan semata-mata untuk tujuan peminat peribadi bukan komersial.
