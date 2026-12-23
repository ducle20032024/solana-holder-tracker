[English](README.md) | [Tiếng Việt](README.vi.md)

# solana-holder-tracker

Chụp toàn bộ danh sách holder của một token Solana, rồi chỉ ra ví nào đã gom thêm hoặc xả bớt giữa hai lần quét đầy đủ.

[![tests](https://github.com/ducle20032024/solana-holder-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/ducle20032024/solana-holder-tracker/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
[![license: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

![Báo cáo mẫu, dựng từ dữ liệu giả](docs/sample-output.png)

*Dữ liệu mẫu: ví và số dư đều giả, được vẽ bằng đúng hàm format báo cáo của chương trình (`python tools/make_demo.py`). Bản động nằm ở [`docs/sample-output.gif`](docs/sample-output.gif). Không phải holder thật, không phải tín hiệu mua/bán.*

> Chỉ để tham khảo. **Không phải lời khuyên đầu tư.** Một ví đang gom hay đang xả không cho biết giá sẽ đi đâu.

## Xây dựng cùng Grok

Tác giả không biết lập trình. Công cụ này được mô tả bằng lời thường rồi do các trợ lý dùng Grok viết, rà soát và kiểm thử, với test, CI và quét riêng tư làm cổng chặn (xem [docs/BUILT_WITH_GROK.md](docs/BUILT_WITH_GROK.md), bằng tiếng Anh). Khi chạy, có thể bật bản tóm tắt Grok tuỳ chọn bằng `XAI_API_KEY`, bằng tiếng Việt (mặc định) hoặc tiếng Anh (`AI_LANG=en` hoặc `--ai-lang en`).

## Vì sao / Công cụ làm gì

Danh sách holder thô vừa dài vừa nhiễu. Pool và vault trông như "cá voi", còn một lần quét bị cắt có thể khiến ví nào cũng giống "ví mới". Công cụ này thận trọng với những gì nó kết luận.

- **Chụp toàn bộ holder.** Với mỗi token trong `tokens.json`, chương trình tải mọi holder qua [Helius](https://www.helius.dev/) (`getTokenAccounts`, phân trang), lưu một ảnh chụp, rồi so với ảnh chụp hợp lệ gần nhất.
- **Gom và xả.** Xếp hạng các ví tăng hoặc giảm nhiều nhất (theo số token và theo % tổng cung), kèm link Solscan. Lần chạy đầu chỉ lưu mốc; từ lần chạy đầy đủ thứ hai mới có so sánh.
- **Không đoán khi dữ liệu xấu.** Bảng xếp hạng, nhãn "ví mới", "đã bán sạch" và "gần như bán sạch" (`GẦN NHƯ BÁN SẠCH`) chỉ xuất hiện khi **cả hai** ảnh chụp đều đầy đủ. Ảnh chụp trông lỗi (quá ít holder, giảm đột ngột) sẽ không được lưu. Kết quả thiếu được ghi là chưa rõ / độ tin cậy thấp.
- **Bức tranh toàn cảnh.** Ngoài danh sách top N, báo cáo cộng tổng mọi ví đổi số dư (ví tăng/giảm, ví mới, ví bán sạch, chênh lệch ròng theo % tổng cung), cho biết hai lần quét cách nhau bao lâu, và biến động ròng của các ví pool/vault đã loại. Một bản ngắn cũng được in ra màn hình.
- **Hạng nắm giữ trên từng dòng.** Mỗi dòng gom / xả ghi hạng của ví trong các ví thường ở lần quét này và lần trước (ví có thể nhảy hạng, ví dụ từ #5645 lên #46). Ví thường = đã bỏ ví pool/vault bị loại và ví nghi pool/CEX.
- **Xu hướng qua nhiều lần quét, kèm giá.** Mỗi ảnh chụp mới lưu thêm giá DexScreener (`priceUsd` của cặp có `liquidity.usd` lớn nhất trong các cặp mà token này là `baseToken`; cặp mà token nằm phía quote bị bỏ qua vì `priceUsd` của cặp đó là giá của token kia; kèm địa chỉ cặp; DexScreener lỗi thì giá để trống, ảnh chụp holder vẫn lưu). Báo cáo thêm một khối nhiều lần quét, chỉ dùng ảnh chụp ĐỦ dữ liệu cách nhau ít nhất `CHAIN_MIN_GAP_HOURS` (ảnh sát hơn bị bỏ): tổng theo nhóm hạng (các ví đang đứng hạng 1–50, 51–70, 71–100 và trên 100 **ở lần này**, cùng số dư của chính các ví đó ở các lần trước), các ví tăng số dư dần (tăng ở ít nhất 2 khoảng, có khoảng mới nhất, và cao hơn đầu chuỗi; ví mới chỉ tính một lần tăng), nhóm ví cùng tăng ở cùng các lần quét (vẫn có thể là một người chia nhiều ví), và thay đổi giá của cả cửa sổ kèm khoảng thời gian. Nếu không ví nào đổi số dư so với lần quét trước, báo cáo vẫn được ghi (khối xu hướng, dòng giá và nhận định) miễn là đã có lần quét trước; chỉ lần quét đầu tiên, chưa có gì để so, thì không có báo cáo đối soát; từ v1.4.3 (vòng 8), lần quét đầu in ra màn hình và lưu riêng vào `wallet_exports/FIRST_SCAN_<thời gian>.txt` khối "ai thật sự đang cầm coin", nhãn gom hay xả theo GMGN, tiềm năng nhóm đang gom, 3 dòng tóm tắt và khối an toàn hợp đồng.
- **Kết luận thận trọng.** Dòng "có ví hoặc nhóm đang tăng số dư, giá chưa tăng nhiều" chỉ hiện khi có ít nhất 3 ảnh chụp như trên, có ví tăng dần hoặc nhóm hạng tăng, giá thay đổi ≤ `ACCUM_MAX_PRICE_RISE_PCT`, và số dư ví thường không giảm ròng. Giá giảm từ `PRICE_DROP_STRONG_PCT` trở lên được ghi "giá đã giảm mạnh". Ảnh chụp cũ không có giá và DexScreener không trả giá quá khứ, nên khi chưa có hai ảnh chụp có giá, báo cáo ghi chưa biết giá đã tăng hay chưa. Riêng: nếu giá tăng từ `DIST_PRICE_RISE_PCT` trở lên so với lần quét được giữ liền trước mà chênh lệch ròng ví thường dưới `DIST_NET_PCT`, báo cáo cảnh báo "Giá đang tăng nhưng số dư các ví thường đang giảm, có thể đang bị xả." (không khẳng định là bán). Số dư tăng có thể là nhận chuyển từ ví khác, chương trình không đọc giao dịch. Chỉ để tham khảo, không phải tín hiệu mua.
- **Lọc pool và vault theo từng token.** Pool và vault được nhận diện động (cặp trên DexScreener, tài khoản đã biết của RugCheck, địa chỉ PDA, cộng file `exclude_wallets.txt` tuỳ chọn). Ví chỉ trông giống pool (địa chỉ PDA, hoặc giữ trên `SUSPECT_PCT` tổng cung) được liệt kê ở mục riêng và không bao giờ bị xếp hạng là ví gom/xả. Không có danh sách ví sàn viết cứng trong code.
- **Ai thật sự đang cầm coin (v1.4.0).** Bỏ ví pool, bonding curve và ví sàn/dịch vụ rồi tính lại % top ví thật đang cầm; gom các ví cùng chủ (cùng nguồn nạp SOL, vào cùng một giây, liên quan ví tạo token); xem nhóm đang gom hay xả và lịch sử của nhóm; tách **dev% và bundle%**; ra **một dòng kết luận Đỏ / Vàng / Chưa thấy cờ đỏ** kèm lý do. Xem mục bên dưới.
- **Tóm tắt và thông báo tuỳ chọn.** Sau khi so sánh, bạn có thể nhờ **Grok (xAI)** hoặc Gemini viết bản tóm tắt ngắn, dễ đọc, và tuỳ chọn gửi báo cáo sang Telegram. Mỗi lần chạy cũng in ước lượng credit Helius trước và sau.

## Ai thật sự đang cầm coin (v1.4.0)

Mục đích: bớt "mua mù". Biết ai đang gom chưa đủ, phải biết những ví đang gom có phải **cùng một chủ** (dev, team, bundle) hay không. Khối này nằm trong mỗi báo cáo, ngay dưới phần tổng kết, và có một dòng **KẾT LUẬN NHANH** ở đầu mỗi token. Lần quét đầu tiên cũng in kết luận ra màn hình (chưa có phần gom/xả vì chưa có gì để so).

**1. Ví thật.** Bỏ khỏi danh sách: ví pool/hạ tầng (DexScreener, RugCheck, `exclude_wallets.txt`), địa chỉ PDA (pool, bonding curve), ví sàn/dịch vụ trong **file nhãn của bạn**, và ví GMGN đánh dấu là pool. Báo cáo ghi **số ví đã loại** và top 10 ví thật cầm bao nhiêu % (kèm con số nếu tính cả pool/sàn để so). *Giả định:* với GMGN, `addr_type == 2` hoặc ví có tên sàn (`exchange`) được coi là pool. Đây là cách đọc dữ liệu GMGN, không phải tài liệu chính thức; nếu GMGN đổi nghĩa trường này thì số ví bị loại sẽ lệch (nên nhìn số ví đã loại trong báo cáo).

**2. Nhóm cùng chủ** (xét `GROUP_TOP_K` ví thật lớn nhất, lần này và lần trước, cộng ví tạo token / ví dev còn giữ coin dù nằm ngoài top):
- **Cùng nguồn nạp SOL đầu tiên**, hoặc ví này nạp SOL cho ví kia. Bỏ nguồn có tên trên GMGN (thường là sàn), nguồn nằm trong file nhãn, và nguồn nạp cho hơn `FUNDER_MAX_WALLETS` (mặc định 8) ví top (giống sàn/router).
- **Vào cùng lúc**: ít nhất `BUNDLE_MIN_WALLETS` ví bắt đầu giữ trong cùng `BUNDLE_WINDOW_SECONDS` giây, và chỉ xét trong `BUNDLE_FIRST_SECONDS` giây đầu (tính từ ví giữ sớm nhất mà GMGN thấy).
- Nhóm gộp qua **từ 2 liên kết khác nhau** (A cùng nguồn với B, B cùng giây với C...) được ghi **"nhóm gộp gián tiếp"**, độ tin cậy thấp hơn.
- Mỗi nhóm có % đang cầm và **đang gom / đang xả / đứng yên** (đổi ít nhất `GROUP_MOVE_PCT`% supply). **Chỉ so các ảnh chụp ĐỦ dữ liệu**; ví vắng trong ảnh chụp bị cắt không bao giờ bị coi là 0. Chưa có cặp ảnh đủ thì ghi **"chưa rõ"**.

**Dev% và bundle% tách riêng** (nhãn của một ví lẻ không "nhuộm" cả cụm):
- **Dev%**: ví tạo token (RugCheck), ví được ví tạo token nạp SOL, ví nằm trong `dev_wallets.json` của dev-tracer (nếu đặt `DEV_TRACER_DIR`).
- **Bundle%**: từng ví **riêng lẻ** có nhãn GMGN bundler/sniper hoặc nằm trong nhóm "vào cùng lúc", và chỉ tính khi **vào trong `BUNDLE_FIRST_SECONDS` giây đầu (mặc định 30) VÀ còn cầm ≥ `BUNDLE_MIN_HOLD_PCT`% supply (mặc định 0.2)**. Ví nhãn GMGN dev/insider (không phải dev thật) cũng tính vào bundle với điều kiện còn cầm đủ. Nhãn bundler của GMGN khá rộng, nên đây vẫn là con số tham khảo.

**3. Lịch sử nhóm (bản nhẹ).** Với `TRACK_MAX_GROUPS` nhóm lớn nhất, tra tối đa `TRACK_WALLETS_PER_GROUP` ví mỗi nhóm và tổng cộng `TRACK_MAX_LOOKUPS` lần trên GMGN (lời/lỗ 30 ngày, tỷ lệ thắng, thời gian giữ; lưu đệm `TRACK_CACHE_HOURS` giờ). Thêm: ví đã gặp ở coin khác bạn từng quét (và đã bán sạch bao nhiêu lần), và danh sách ví dev của dev-tracer. Kết quả: *có lịch sử lời*, *có dấu hiệu chuyên xả*, *lịch sử lẫn lộn*, hoặc **chưa đủ dữ liệu** (ví mới tạo thường rơi vào đây; chương trình không đoán).

**4. Kết luận** (lấy lý do nặng nhất). Dòng nào cũng kết thúc bằng "(tham khảo, không phải tín hiệu mua)":

| Mức | Khi nào (mặc định, đổi trong `.env`) |
|---|---|
| 🔴 Đỏ | dev% ≥ `VERDICT_RED_DEV_PCT` (10%); hoặc dev+bundle ≥ `VERDICT_RED_DEVBUNDLE_PCT` (20%) **và** (có ≥ 2 lần quét ĐỦ dữ liệu **hoặc** dev% vượt ngưỡng); hoặc dev+bundle ≥ `VERDICT_YELLOW_DEVBUNDLE_PCT` (10%) mà đang xả; hoặc **bất kỳ** nhóm cùng nguồn tiền nào cầm ≥ `VERDICT_RED_GROUP_PCT` (15%); hoặc top 10 ví thật ≥ `VERDICT_RED_TOP10_PCT` (50%); hoặc nhóm có dấu hiệu chuyên xả cầm ≥ `VERDICT_YELLOW_GROUP_PCT` (8%); hoặc giá tăng mà nhóm lớn đang xả |
| 🟡 Vàng | dev% ≥ `VERDICT_YELLOW_DEV_PCT` (5%); dev+bundle ≥ 10%; nhóm lớn nhất ≥ 8%; top 10 ví thật ≥ `VERDICT_YELLOW_TOP10_PCT` (30%); có nhóm chuyên xả; có cảnh báo xả; GMGN không trả dữ liệu; lần quét chưa đủ dữ liệu. **Nếu dev+bundle ≥ 20% chỉ nhờ nhãn GMGN và mới có 1 lần quét đủ, kết luận tối đa là Vàng** và ghi "dựa trên nhãn GMGN" |
| 🟢 Chưa thấy cờ đỏ | không dính điều nào ở trên. Đây **không** phải "an toàn" hay tín hiệu mua: chỉ là các kiểm tra trên chưa bắt được gì |

Ví dụ: `🔴 Đỏ: Nhóm dev+bundle cầm 38.0% (dev 0.0%, bundle 38.0%), đang xả. (tham khảo, không phải tín hiệu mua)`

**Dòng kết luận có gửi đi đâu không?** Dòng này nằm trong file báo cáo, màn hình và tin Telegram (nếu bạn bật Telegram). Nó **chỉ gửi sang Grok khi bạn đã bật Grok** (có `XAI_API_KEY` / `AI_PROVIDER=grok`), như phần tóm tắt AI; nó không chứa địa chỉ ví, chỉ có số % và lý do.

**Nguồn dữ liệu và credit.** Nguồn chính là GMGN (công khai, **0 credit Helius**): một lần gọi danh sách holder mỗi token (cho nguồn nạp SOL, thời điểm bắt đầu giữ, nhãn bundler/sniper) và tối đa `TRACK_MAX_LOOKUPS` lần tra ví. GMGN chặn thư viện requests thường nên cần gói **`curl_cffi`** (đã có trong `requirements.txt`; kiểm bằng `python -c "import curl_cffi"`). Hiện **chưa kiểm trên Python 3.14**: nếu cài lỗi thì chương trình vẫn chạy, phần nhóm ví ghi "chưa đủ dữ liệu". **Ngắt mạch:** mỗi coin chỉ được gọi GMGN tối đa `GMGN_MAX_SECONDS` (60) giây; gặp HTTP 403/429 hoặc 2 lỗi liên tiếp là dừng. Helius chỉ dùng dự phòng khi GMGN thiếu nguồn nạp: tối đa `FUNDER_HELIUS_MAX` ví mỗi token, mỗi ví 2 credit, kết quả tốt lưu mãi, còn lỗi/không tìm thấy được nhớ `FUNDER_FAIL_TTL_HOURS` giờ (và Helius lỗi thì nghỉ cả đợt) nên không tốn lại mỗi lần quét. Ví có từ 1000 giao dịch trở lên thì không dò. Đặt `FUNDER_HELIUS_MAX=0` để không tốn thêm credit nào.

**Bộ đệm** nằm trong `holder_data/` (đã git ignore): `holder_data/<KÝ_HIỆU>/groups_cache.json` (thông tin ví theo coin), `holder_data/_cache/funders.json` (nguồn nạp Helius), `holder_data/_cache/gmgn_wallets.json` (tra ví GMGN, `TRACK_CACHE_HOURS` giờ). Xoá thư mục `_cache` là tra lại từ đầu.

**File nhãn của bạn** (không bao giờ lên GitHub): đặt file JSON vào thư mục `labels/` cạnh script (đã git ignore), hoặc trỏ `LABEL_FILES=đường/dẫn/a.json,đường/dẫn/b.json`, hoặc `DEV_TRACER_DIR=` tới thư mục dev-tracer để đọc `data/cex_wallets.json`, `data/custom_labels.json`, `labels/services.json` và `dev_wallets.json` (chỉ đọc). Nhận dạng `{"wallets": {...}}`, `{"labels": {...}}`, `{địa_chỉ: nhãn}` hoặc `[địa_chỉ, ...]`.

**Giới hạn.** Nhóm chỉ là suy đoán: một người vẫn có thể dùng nhiều nguồn tiền khác nhau, và hai người lạ có thể rút từ cùng một ví trung gian. Lịch sử nhóm chỉ là 30 ngày gần nhất của vài ví. Chỉ để tham khảo, không phải tín hiệu mua.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GROUPS_ENABLED` | `1` | `0` = tắt cả khối này. |
| `GMGN_ENABLED` | `1` | `0` = không gọi GMGN (thiếu dữ liệu nguồn tiền/bundle). |
| `GMGN_MAX_SECONDS` | `60` | Tổng thời gian gọi GMGN tối đa cho mỗi coin (ngắt mạch). |
| `GROUP_TOP_K` | `50` | Số ví thật lớn nhất được xét gom nhóm. |
| `FUNDER_MAX_WALLETS` | `8` | Nguồn nạp cho hơn ngần này ví top thì bỏ (giống sàn/router). |
| `BUNDLE_WINDOW_SECONDS` / `BUNDLE_MIN_WALLETS` | `1` / `3` | "Vào cùng lúc". |
| `BUNDLE_FIRST_SECONDS` | `30` | Bundler/sniper chỉ tính nếu vào trong ngần này giây đầu. |
| `BUNDLE_MIN_HOLD_PCT` | `0.2` | ... và còn cầm ít nhất ngần này % supply. |
| `GROUP_MOVE_PCT` | `0.1` | Nhóm đổi từ ngần này % supply mới tính là gom/xả. |
| `FUNDER_HELIUS_MAX` | `10` | Số ví tối đa dò nguồn nạp bằng Helius mỗi token (2 credit/ví). |
| `FUNDER_FAIL_TTL_HOURS` | `24` | Nhớ lần dò Helius lỗi/không thấy bao lâu. |
| `TRACK_MAX_GROUPS` / `TRACK_WALLETS_PER_GROUP` / `TRACK_MAX_LOOKUPS` | `5` / `3` / `12` | Giới hạn tra lịch sử trên GMGN. |
| `TRACK_CACHE_HOURS` | `24` | Giữ kết quả tra ví bao lâu. |
| `VERDICT_RED_DEV_PCT` / `VERDICT_YELLOW_DEV_PCT` | `10` / `5` | Ngưỡng dev% riêng. |
| `VERDICT_*_DEVBUNDLE_PCT`, `_GROUP_PCT`, `_TOP10_PCT` | xem bảng trên | Các ngưỡng Đỏ/Vàng còn lại. |
| `LABEL_FILES` / `DEV_TRACER_DIR` | để trống | File nhãn của bạn / thư mục dev-tracer (chỉ đọc). |

## Bắt đầu nhanh

Cần **Python 3.10 trở lên** và khóa Helius ([dashboard.helius.dev](https://dashboard.helius.dev)). Khóa là bắt buộc; công cụ này không chuyển sang RPC công khai của Solana.

**Linux / macOS:**

```bash
git clone https://github.com/ducle20032024/solana-holder-tracker.git
cd solana-holder-tracker
python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env && cp tokens.example.json tokens.json
```

Mở `.env` và điền `HELIUS_API_KEY=` **trước khi chạy chương trình**. Đồng thời sửa `tokens.json` thành `{"KÝ_HIỆU": "<địa chỉ mint>"}`. File `tokens.example.json` chỉ chứa mint giả, không phải token để theo dõi. Không đưa `.env` hay `tokens.json` lên GitHub (cả hai đã được git ignore).

Sau đó:

```bash
python holder_tracker.py --once
```

**Windows** (PowerShell):

```powershell
git clone https://github.com/ducle20032024/solana-holder-tracker.git
cd solana-holder-tracker
py -3 -m venv venv; .\venv\Scripts\Activate.ps1; pip install -r requirements.txt
copy .env.example .env; copy tokens.example.json tokens.json
```

Mở `.env` và điền `HELIUS_API_KEY=` **trước khi chạy chương trình**. Sửa `tokens.json` như trên. Sau đó:

```powershell
python holder_tracker.py --once
```

Chạy lặp: `python holder_tracker.py --loop 3600` (khoảng cách tối thiểu là 60 giây). Kết quả nằm ở `holder_data/` (ảnh chụp) và `wallet_exports/` (báo cáo). `python holder_tracker.py --version` in ra số phiên bản; cùng số đó cũng hiện ở đầu báo cáo.

Tuỳ chọn: đặt `XAI_API_KEY=` trong `.env` để có bản tóm tắt Grok (mặc định tiếng Việt; thêm `--ai-lang en` để nhận bản tiếng Anh); các biến bên dưới dùng cho Gemini và Telegram.

## An toàn hợp đồng và phân bổ ví thật (v1.4.2)

Khối mới nằm trong báo cáo, ngay dưới phần "Ai thật sự đang cầm coin". Lần quét đầu tiên cũng in khối này ra màn hình. Chỉ để tham khảo, không phải tín hiệu mua/bán. Tắt cả khối bằng `INSIGHTS_ENABLED=0`.

**1. An toàn hợp đồng** (đọc từ báo cáo RugCheck mà chương trình đã lấy để loại pool, **không gọi lại**, 0 credit Helius):
- **Quyền mint** và **quyền đóng băng ví (freeze)**: còn hiệu lực thì kết luận **Đỏ**. RugCheck không có trường đó, hoặc RugCheck lỗi, thì ghi **"chưa kiểm tra được"** và không đổi kết luận.
- **LP khóa/đốt**: chọn pool để xét như sau. Nếu pool có thanh khoản lớn nhất thuộc `pump_fun_amm`, `raydium_cpmm` hoặc `raydium_clmm` thì dùng pool đó. Nếu không, dùng pool lớn nhất thuộc ba loại này, nhưng chỉ khi nó chiếm ít nhất 10% tổng thanh khoản. Còn lại ghi **"chưa xác định được LP khóa"**. Pool được xét mà khóa dưới 50% thì **Vàng** (không bao giờ Đỏ vì LP). Không dùng ngưỡng 80%, và không cộng tỷ lệ khóa của mọi pool, vì một số loại pool (ví dụ Meteora DLMM) được RugCheck ghi 0% dù LP không hề mở.
- **Token-2022**: có **phí chuyển** khác 0 thì **Vàng** và ghi mức phí. Có **permanentDelegate** (một địa chỉ được chuyển/đốt token của người khác) thì **Đỏ**. Có `transferHook`, `pausableConfig`, `defaultAccountState` thì ghi ra để biết.
- Điểm rủi ro `score_normalised` và tên các cảnh báo của RugCheck chỉ để tham khảo.

**2. Vùng 0,3%–1% nguồn cung** (chỉ ví thật, sau khi đã loại như phần "Ví thật"): số ví, tổng % vùng đang giữ, và các **cụm từ 3 ví trở lên có số dư gần bằng nhau** (sắp giảm dần, cụm mới bắt đầu khi số dư nhỏ hơn ví lớn nhất của cụm quá 1%). Các cụm cộng lại giữ từ `BAND_YELLOW_PCT` (mặc định 8%) thì **Vàng**. Vùng lớn **không** tự bị coi là xấu, vì coin lâu năm có nhiều holder cỡ vừa.

**3. Top 20 và top 50 ví thật** hiện cạnh top 10. Chỉ để xem, không thêm ngưỡng kết luận.

**4. Mạng insider của RugCheck**: lấy đồ thị công khai `/v1/tokens/{mint}/insiders/graph` (0 credit Helius), rồi cộng số dư **hiện tại** của các ví trong đồ thị theo lần quét này (ví nằm ở nhiều mạng chỉ tính một lần). Không lấy được đồ thị thì chỉ hiện số mạng và ghi rằng số liệu insider của RugCheck **có thể đã cũ**. Chương trình không dùng số "đang giữ" mà RugCheck ghi sẵn, vì số đó có thể cũ. Chỉ để tham khảo, không cộng vào dev/bundle.

**5. Tài khoản do chương trình sở hữu** (bật mặc định): gọi `getMultipleAccounts` cho `PROGRAM_OWNER_TOP` (mặc định 200) chủ sở hữu lớn nhất, 100 địa chỉ mỗi lần, tức khoảng **2 credit Helius mỗi token**. Nếu tài khoản chủ sở hữu tồn tại và thuộc một chương trình (không phải System Program), ví đó được ghi **"do chương trình sở hữu"** (vault/escrow...), tách khỏi ví thật nhưng vẫn được liệt kê. Tài khoản không tồn tại thì **không** coi là vault. Tắt bằng `CHECK_PROGRAM_OWNERS=0`. Gọi lỗi thì chạy tiếp và ghi "chưa kiểm tra được".

Các cờ Đỏ/Vàng mới được gộp vào kết luận: kết luận chỉ có thể giữ nguyên hoặc nặng hơn, không bao giờ nhẹ đi. Dòng **KẾT LUẬN NHANH** ở đầu token dùng kết luận đã gộp.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `INSIGHTS_ENABLED` | `1` | `0` = tắt cả khối v1.4.2. |
| `CHECK_PROGRAM_OWNERS` | `1` | `0` = không kiểm tra tài khoản do chương trình sở hữu (tiết kiệm khoảng 2 credit mỗi token). |
| `PROGRAM_OWNER_TOP` | `200` | Số chủ sở hữu lớn nhất được kiểm tra (tối đa 1000). |
| `INSIDER_GRAPH` | `1` | `0` = không lấy đồ thị insider RugCheck. |
| `BAND_YELLOW_PCT` | `8` | Các cụm số dư gần bằng nhau trong vùng 0,3%–1% giữ từ mức này (% supply) thì Vàng. |

## Gom hay xả và tiềm năng nhóm đang gom (v1.4.3)

- **Ngay ở lần quét đầu**, chương trình đọc số liệu mua/bán/chuyển mà GMGN đã trả trong danh sách holder (0 credit Helius thêm) và gắn nhãn cho từng ví thật và từng nhóm: *nhận chuyển vào, không tự mua*, *đã bán bớt* (đã bán từ 10% trở lên), *đã mua rồi chuyển bớt đi* (chuyển đi từ 30% lượng đã mua, có ghi tỷ lệ; chuyển đi không có nghĩa là xả, vì token có thể sang ví khác của cùng chủ), *mua thêm*, *đã mua và chưa bán*, *chưa rõ*.
- Danh sách GMGN thường chỉ có 50 ví dù xin 100, nên ví ngoài danh sách ghi *ngoài danh sách GMGN (N ví đầu): chưa rõ*.
- Có từ 2 lần quét đủ dữ liệu thì so sánh số dư là căn cứ chính, nhãn GMGN ghi bên cạnh để đối chiếu.
- **Tiềm năng nhóm đang gom**: một dòng cho mỗi nhóm hoặc ví đứng riêng đang gom, dùng lịch sử GMGN 30 ngày, thời gian giữ coin này và % đã bán trên coin này. Nhóm đang gom được tra trước. Nhóm không ví nào lời và lỗ đã chốt thì ghi *lịch sử lỗ*; nhãn này không đổi mức kết luận.
- **Kết luận** nói riêng hai lớp: nhóm/ví lớn đang gom, và số dư ví thường (cả cửa sổ và khoảng mới nhất, có ngày).
- Cuối khối có **3 dòng tóm tắt**: ai đang cầm, gom hay xả, nhóm đang gom có tiềm năng không. Chỉ để tham khảo, không phải tín hiệu mua.

## Cách hoạt động

```mermaid
flowchart LR
  A[tokens.json] --> B[Tải mọi holder qua Helius]
  B --> C[Chỉ lưu ảnh chụp khi trông đầy đủ]
  C --> D[So với ảnh chụp hợp lệ gần nhất]
  D --> E[Xếp hạng ví gom và ví xả]
  E --> F["Tóm tắt Grok hoặc Gemini, tuỳ chọn"]
  E --> G["Telegram, tuỳ chọn"]
```

Các biến hữu ích trong `.env` (chỉ `HELIUS_API_KEY` là bắt buộc):

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `HELIUS_API_KEY` | (bắt buộc) | Khóa Helius của bạn. Không bao giờ đưa lên GitHub. |
| `AI_PROVIDER` | để trống (tự chọn) | Chỉ nhận `grok`, `gemini` hoặc `none`. Để trống thì chương trình tự chọn: có `XAI_API_KEY` thì dùng `grok`; nếu còn cờ cũ `USE_GEMINI=1` thì dùng `gemini`; không thì `none`. Đừng ghi `auto` — giá trị đó không hợp lệ và chương trình sẽ tắt AI. |
| `AI_LANG` | `vi` | Ngôn ngữ bản tóm tắt AI: `vi` (mặc định) hoặc `en`. Cờ dòng lệnh `--ai-lang vi` hoặc `--ai-lang en` được ưu tiên hơn. Chỉ đổi phần chỉ dẫn và ngôn ngữ trả lời; dữ liệu gửi đi không đổi. |
| `XAI_API_KEY` / `XAI_MODEL` | model `grok-4.7` | Khóa và model xAI cho bản tóm tắt Grok ([console.x.ai](https://console.x.ai)). |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | — | Chỉ khi `AI_PROVIDER=gemini` (`pip install -r requirements-gemini.txt`). Bạn phải tự điền tên model. |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | để trống = tắt | Gửi Telegram, tuỳ chọn. |
| `MAX_PAGES` | `20` | Số trang mỗi token (1 trang = 1000 token account = 10 credit Helius). |
| `KEEP_SNAPSHOTS` | `48` | Số ảnh chụp giữ lại cho mỗi token. |
| `TOP_N` | `10` | Số ví hiện trong mỗi bảng gom / xả. |
| `SUSPECT_PCT` | `5` | Ví giữ trên % này của tổng cung bị gắn nhãn "nghi pool/CEX". |
| `EXCLUDE_SUSPECTS` | `0` | `1` = ẩn hẳn những ví bị nghi (mặc định: được tách riêng ở mục khác, không xếp hạng). |
| `HELIUS_PAGINATION` | `auto` | `auto`: trang 1 rồi đi theo `cursor` nếu Helius trả về. `cursor`: chỉ dùng cursor (không có cursor thì chuyển sang số trang). `page`: chỉ dùng số trang. Chế độ đã dùng được in ra và lưu trong snapshot. |
| `COVERAGE_MIN` | `0.995` | Tổng số dư holder ÷ tổng cung thấp hơn mức này thì snapshot bị đánh dấu **CHƯA ĐỦ** (`undersupply`): trang lệch có thể làm sót account. |
| `OVERSUPPLY_TOL_PCT` | `0.1` | Tổng holder vượt tổng cung quá % này thì snapshot bị đánh dấu **CHƯA ĐỦ** (`oversupply`), vẫn lưu chứ không bỏ. |
| `VERDICT_NET_TOL` | `0` | Dòng xanh "ví độc lập đang gom" chuyển sang Vàng khi số dư ví thường giảm ròng quá % supply này. |
| `KEEP_DIAGNOSTICS` | `10` | Số file chẩn đoán giữ lại mỗi token (`diagnostic_<loại>_<giờ>.json`, chỉ địa chỉ công khai). |
| `CHAIN_MIN_GAP_HOURS` | `2` | Xu hướng nhiều lần quét: bỏ ảnh chụp cách ảnh đã giữ dưới số giờ này. Khác với cảnh báo hai lần quét quá sát (10 phút). |
| `CHAIN_MAX_SNAPSHOTS` | `4` | Số ảnh chụp tối đa trong chuỗi (tối thiểu 3 = 2 khoảng). |
| `ACCUM_MAX_PRICE_RISE_PCT` | `15` | "Giá chưa tăng nhiều" = giá trong cửa sổ thay đổi ≤ % này. Giá giảm cũng thỏa. |
| `PRICE_DROP_STRONG_PCT` | `30` | Giá giảm từ % này trở lên thì ghi "giá đã giảm mạnh". |
| `DIST_PRICE_RISE_PCT` | `5` | Cảnh báo xả: giá tăng từ % này trở lên so với lần quét được giữ liền trước... |
| `DIST_NET_PCT` | `0` | ...và chênh lệch ròng ví thường dưới % tổng cung này. |

File khoá chạy đơn giúp hai tiến trình không ghi đè nhau.

## Cách dùng Grok

Dự án được thiết kế và viết với các trợ lý lập trình dùng Grok. Tác giả không phải lập trình viên: người viết đặc tả, chạy thử và báo lỗi; các trợ lý viết code, rà soát và viết test.

Khi chạy, chương trình cũng **có thể gọi API Grok (xAI)** để viết bản tóm tắt ngắn cho báo cáo đã xong, nếu `AI_PROVIDER=grok` hoặc khi đã có `XAI_API_KEY` mà `AI_PROVIDER` để trống. Lời gọi là `POST https://api.x.ai/v1/chat/completions` (tương thích OpenAI). Model mặc định là `grok-4.7` (đổi bằng `XAI_MODEL`). Bản thân công cụ vẫn chạy khi không có khóa AI. Gemini là nhà cung cấp tuỳ chọn riêng.

Dữ liệu gửi sang nhà cung cấp AI: chỉ các số liệu công khai trên chuỗi (ký hiệu token, địa chỉ ví công khai, thay đổi số dư, % tổng cung). Không gửi khóa API, đường dẫn file, hay dữ liệu cá nhân trên máy. Prompt yêu cầu mô tả dữ liệu, nêu hạn chế, **không đoán giá và không đưa lời khuyên đầu tư**. Với Grok, chỉ host `https://api.x.ai` được phép (kiểm tra host, từ chối chuyển hướng, có timeout và thử lại). Khóa bị che trong mọi dòng log. Nếu gọi AI lỗi, chương trình bỏ qua phần tóm tắt và vẫn chạy tiếp.

Bộ test giả lập API này. Kho này chưa được chạy thử với khóa xAI thật, nên hãy thử trước với một token nhỏ.

## An toàn và quyền riêng tư

- **Chỉ để nghiên cứu, không phải lời khuyên đầu tư.** Một người có thể chia tiền ra nhiều ví, nên "ví mới đang gom" chưa chắc là người mới. Ảnh chụp là tại một thời điểm: mua rồi bán giữa hai lần chạy sẽ không thấy. Nhận diện pool/sàn chỉ là heuristic, có thể sót hoặc gắn nhầm.
- Khóa API chỉ để trong `.env` (đã được git ignore). `.env.example` chỉ có chỗ trống. Một unit test quét kho mã để tìm chuỗi giống khóa.
- Nếu bật AI, địa chỉ ví công khai và % tổng cung trong báo cáo sẽ được gửi sang nhà cung cấp đó (xAI hoặc Google). Đừng bật nếu bạn không muốn điều này.
- Chương trình chỉ gọi dữ liệu blockchain công khai và các API công khai (Helius, DexScreener, RugCheck, GMGN từ v1.4.0, và tuỳ chọn xAI, Google hoặc Telegram).
- Nếu token có nhiều hơn `MAX_PAGES × 1000` token account, ảnh chụp bị cắt và chương trình **không xếp hạng**. Trang Helius không sắp theo số dư, nên ví có nhiều token account có thể bị đếm thiếu khi chạm trần; token Token-2022 có tính năng đặc biệt cũng có thể hành xử khác.
- Công cụ không ký, không gửi giao dịch và không bao giờ cần private key hay seed phrase.

## Kiểm thử và CI

```bash
pip install -r requirements-dev.txt
pytest -q
```

Mọi lời gọi HTTP đều được giả lập: test chạy không cần mạng và không cần khóa. Trên cây mã này, bộ test cho **260 passed**.

CI nằm ở [`.github/workflows/tests.yml`](.github/workflows/tests.yml): chạy `ruff check .` và `pytest -q` trên Python **3.10** và **3.12**.

Tạo lại ảnh mẫu: `pip install -r requirements-demo.txt && python tools/make_demo.py`.

## Nhật ký thay đổi

Xem [CHANGELOG.md](CHANGELOG.md).

## Hướng đi tiếp

Kho này chưa có file lộ trình riêng. Các bước hợp lý tiếp theo, không hẹn ngày:

- Tuỳ chọn: thêm job CI trên Windows (CI hiện chỉ chạy Ubuntu).
- Đánh dấu ví gom hoặc xả xuyên suốt nhiều ảnh chụp, không chỉ hai lần gần nhất, và thêm tổng cộng trong báo cáo.

## Giấy phép

[MIT](LICENSE). Copyright (c) 2026 ducle20032024. Bạn tự chịu rủi ro khi sử dụng. Memecoin rủi ro rất cao, có thể mất toàn bộ số tiền.

v1.4.3: danh sách holder GMGN dùng để gắn nhãn được lưu ở `holder_data/<token>/gmgn_holders_latest.json` (chỉ các trường cần cho nhãn, không đưa lên git).
