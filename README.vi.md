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
- **Xu hướng qua nhiều lần quét, kèm giá.** Mỗi ảnh chụp mới lưu thêm giá DexScreener (`priceUsd` của cặp có `liquidity.usd` lớn nhất trong các cặp mà token này là `baseToken`; cặp mà token nằm phía quote bị bỏ qua vì `priceUsd` của cặp đó là giá của token kia; kèm địa chỉ cặp; DexScreener lỗi thì giá để trống, ảnh chụp holder vẫn lưu). Báo cáo thêm một khối nhiều lần quét, chỉ dùng ảnh chụp ĐỦ dữ liệu cách nhau ít nhất `CHAIN_MIN_GAP_HOURS` (ảnh sát hơn bị bỏ): tổng theo nhóm hạng (các ví đang đứng hạng 1–50, 51–70, 71–100 và trên 100 **ở lần này**, cùng số dư của chính các ví đó ở các lần trước), các ví tăng số dư dần (tăng ở ít nhất 2 khoảng, có khoảng mới nhất, và cao hơn đầu chuỗi; ví mới chỉ tính một lần tăng), nhóm ví cùng tăng ở cùng các lần quét (vẫn có thể là một người chia nhiều ví), và thay đổi giá của cả cửa sổ kèm khoảng thời gian. Nếu không ví nào đổi số dư so với lần quét trước, báo cáo vẫn được ghi (khối xu hướng, dòng giá và nhận định) miễn là đã có lần quét trước; chỉ lần quét đầu tiên, chưa có gì để so, thì không ra báo cáo.
- **Kết luận thận trọng.** Dòng "có ví hoặc nhóm đang tăng số dư, giá chưa tăng nhiều" chỉ hiện khi có ít nhất 3 ảnh chụp như trên, có ví tăng dần hoặc nhóm hạng tăng, giá thay đổi ≤ `ACCUM_MAX_PRICE_RISE_PCT`, và số dư ví thường không giảm ròng. Giá giảm từ `PRICE_DROP_STRONG_PCT` trở lên được ghi "giá đã giảm mạnh". Ảnh chụp cũ không có giá và DexScreener không trả giá quá khứ, nên khi chưa có hai ảnh chụp có giá, báo cáo ghi chưa biết giá đã tăng hay chưa. Riêng: nếu giá tăng từ `DIST_PRICE_RISE_PCT` trở lên so với lần quét được giữ liền trước mà chênh lệch ròng ví thường dưới `DIST_NET_PCT`, báo cáo cảnh báo "Giá đang tăng nhưng số dư các ví thường đang giảm, có thể đang bị xả." (không khẳng định là bán). Số dư tăng có thể là nhận chuyển từ ví khác, chương trình không đọc giao dịch. Chỉ để tham khảo, không phải tín hiệu mua.
- **Lọc pool và vault theo từng token.** Pool và vault được nhận diện động (cặp trên DexScreener, tài khoản đã biết của RugCheck, địa chỉ PDA, cộng file `exclude_wallets.txt` tuỳ chọn). Ví chỉ trông giống pool (địa chỉ PDA, hoặc giữ trên `SUSPECT_PCT` tổng cung) được liệt kê ở mục riêng và không bao giờ bị xếp hạng là ví gom/xả. Không có danh sách ví sàn viết cứng trong code.
- **Tóm tắt và thông báo tuỳ chọn.** Sau khi so sánh, bạn có thể nhờ **Grok (xAI)** hoặc Gemini viết bản tóm tắt ngắn, dễ đọc, và tuỳ chọn gửi báo cáo sang Telegram. Mỗi lần chạy cũng in ước lượng credit Helius trước và sau.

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
- Chương trình chỉ gọi dữ liệu blockchain công khai và các API công khai (Helius, DexScreener, RugCheck, và tuỳ chọn xAI, Google hoặc Telegram).
- Nếu token có nhiều hơn `MAX_PAGES × 1000` token account, ảnh chụp bị cắt và chương trình **không xếp hạng**. Trang Helius không sắp theo số dư, nên ví có nhiều token account có thể bị đếm thiếu khi chạm trần; token Token-2022 có tính năng đặc biệt cũng có thể hành xử khác.
- Công cụ không ký, không gửi giao dịch và không bao giờ cần private key hay seed phrase.

## Kiểm thử và CI

```bash
pip install -r requirements-dev.txt
pytest -q
```

Mọi lời gọi HTTP đều được giả lập: test chạy không cần mạng và không cần khóa. Trên cây mã này, bộ test cho **136 passed**.

CI nằm ở [`.github/workflows/tests.yml`](.github/workflows/tests.yml): chạy `ruff check .` và `pytest -q` trên Python **3.10** và **3.12**.

Tạo lại ảnh mẫu: `pip install -r requirements-demo.txt && python tools/make_demo.py`.

## Hướng đi tiếp

Kho này chưa có file lộ trình riêng. Các bước hợp lý tiếp theo, không hẹn ngày:

- Tuỳ chọn: thêm job CI trên Windows (CI hiện chỉ chạy Ubuntu).
- Đánh dấu ví gom hoặc xả xuyên suốt nhiều ảnh chụp, không chỉ hai lần gần nhất, và thêm tổng cộng trong báo cáo.

## Giấy phép

[MIT](LICENSE). Copyright (c) 2026 ducle20032024. Bạn tự chịu rủi ro khi sử dụng. Memecoin rủi ro rất cao, có thể mất toàn bộ số tiền.
