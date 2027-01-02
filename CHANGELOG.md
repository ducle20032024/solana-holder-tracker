# Changelog

## 1.4.8
- Giữ nguyên cách gom nhóm như v1.4.7 (không thêm ví đã thoát vào danh sách gom nhóm, không đổi giới hạn 8 ví/nguồn nạp,
  không nối thêm nhóm). Ví dev/team (ví tạo token, ví được ví tạo token nạp SOL, ví dev-tracer) từng giữ coin trong cửa sổ
  so sánh đã chọn (`_chain_snaps`) nhưng nay về 0 chỉ được gắn vào tập tính biến động của nhóm dev khớp nhất và của
  `dev` / `dev+bundle`, giúp không làm mất phần bán ra (như ví dev ngoài top 50 bán sạch).
- Trạng thái mới `nghi_chuyen` ("nghi chuyển sang ví khác, không tính là xả") cho nhóm, `dev` và `dev+bundle`:
  - Khi một ví trong tập về 0 và một ví mới ngoài tập nhận đúng cùng số dư thô (>= 0.05% supply, ghép duy nhất hai chiều,
    và ví nhận phải qua bộ lọc ví thật `real_holder_view` — nếu ví nhận là pool/sàn/program thì vẫn tính là bán),
    hệ thống theo dõi lô coin ở ví nhận với trần đơn điệu giảm (monotone cap: mỗi lần quét `cap = min(cap, số dư ví nhận)`,
    nếu ví nhận bán bớt rồi mua lại thì trần không tăng lại; quy ước khi ví nhận mua thêm rồi bán một phần thì phần ví nhận
    tự mua được coi là bán trước).
  - Nếu bỏ phần nghi chuyển đó mà trạng thái không còn "đang xả", trạng thái đổi thành `nghi_chuyen` (không kích hoạt
    nhánh Đỏ b2/b3). Nếu phần giảm thật còn lại vẫn đủ "đang xả" thì giữ `xa`. Nếu trạng thái vốn là `gom`/`yen` thì giữ nguyên.
  - Chuỗi chuyển A -> B -> C được theo dõi như một lô; nếu quay về tập M thì đóng lô. Chuyển giữa hai ví cùng trong tập M
    là chuyển nội bộ (không điều chỉnh, và ví nhận hiện thuộc M thì tính nội bộ cho cả cửa sổ).
- Kết luận hành động với nghi chuyển ví đáng kể (nhóm >= 8% hoặc dev+bundle >= 5%, xét cả số dư hiện tại, lần trước và
  ngay trước lúc chuyển):
  - Hành động 🟢 Xanh bị hạ trần xuống 🟡 Vàng ("CHƯA NÊN VÀO"), giữ nguyên 🟡 Vàng và 🔴 Đỏ.
  - Dòng hành động ghi rõ ví gửi -> ví nhận, tỷ lệ % và tình trạng còn lại (hoặc đã bán hết / đã quay về).
  - Khi cả b2 và b3 cùng nổ trên cùng một tập biến động, giữ đủ 2 mã nhánh nội bộ nhưng gộp câu lý do hiển thị.
- Hậu tố lưu ý ngắn gọn trên dòng Dev, Dev + bundle, dòng nhóm và console: tách rõ bán hết, nghi chuyển ra ngoài, và chuyển
  nội bộ theo tập M của từng dòng; bỏ qua mức bụi (< 0.01% supply).
- Câu "Số dư ví thường giảm ròng" ở KẾT LUẬN NHANH và cả hai nhánh Nhận định: dùng nhất quán ngưỡng vùng nhiễu `>= -0.15%`
  để ghi rõ "giảm ròng ở khoảng mới nhất, cả cửa sổ không giảm" hoặc "..., cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu".
- Dòng Xu hướng, `_disp_pct` và `_move_str`: giá trị rất nhỏ khác 0 không hiện thành `-0.00%` / `+0.00%`, `-0.0` hiện `+0.00`.

## 1.4.7
- KẾT LUẬN NHANH: lý do Vàng "không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" dùng mức nhỏ nhất của cả cửa sổ và khoảng mới nhất.
  Khi cả cửa sổ không giảm mà chỉ khoảng mới nhất giảm, hoặc mức giảm chưa quá vùng nhiễu 0.15% supply, câu này nói sai
  (baton 31/12: cả cửa sổ +1.01%, khoảng mới nhất -0.07%, câu sau lại ghi "không giảm ròng"). Nay ghi
  "giảm nhẹ trong vùng nhiễu (...)" hoặc "giảm ròng ở khoảng mới nhất ...". Nếu khoảng mới nhất giảm quá 0.15% supply,
  ghi "cả cửa sổ không giảm (...)" khi cả cửa sổ từ 0 trở lên, hoặc "cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu (...)"
  khi cả cửa sổ giảm nhưng chưa quá 0.15%. Giữ câu cũ khi cả cửa sổ giảm quá 0.15%. Danh sách lý do Đỏ/Vàng trả về dùng cùng câu.
  Các câu mới hiện thêm chữ số thập phân cho giá trị rất nhỏ khác 0, tránh hiện -0.00% hoặc +0.00%.
  Chỉ đổi chữ, mức Đỏ/Vàng/Xanh không đổi.
- Dòng Hành động khi chặn mua đuổi: nếu khoảng mới nhất không tăng quá 15% mà cả cửa sổ tăng > 25%, ghi
  "giá cả cửa sổ đã tăng mạnh (+73.20%), khoảng mới nhất +0.87%" thay cho "giá đã tăng mạnh (+0.87% khoảng mới nhất / +73.20% cả cửa sổ)"
  (baton 31/12). Điều kiện chặn không đổi.
- Dòng Xu hướng: "hạng 1–50: a -> b" thành "các ví đang ở hạng 1–50: a -> b", vì đây là số dư của các ví đang đứng hạng 1–50
  ở lần quét này (không xếp hạng lại), không phải tỷ trọng top 50 ở từng lần quét (Punch 31/12: các ví đang ở hạng 1–50
  31.43% -> 33.33%, nhưng top 50 ví thật 34.89% -> 33.33%). Áp dụng cho cả trường hợp hai lần quét và trường hợp từ ba lần quét trở lên.
- Thêm test cho các ngưỡng vùng nhiễu và ngưỡng chặn mua đuổi; không thay đổi quyết định, màu sắc hoặc ngưỡng.

## 1.4.6
- `ĐANG ĐƯỢC GOM`: hạng 1–50 phải tăng ít nhất `group_move_pct` (0.1% supply) ở cả cửa sổ lẫn khoảng mới nhất, cùng ngưỡng
  với "đang gom" của từng nhóm. Tăng rất nhỏ như AgenC 29/12 (+0.03%) nay là `KHÔNG THẤY GOM, KHÔNG THẤY XẢ`.
- Nghi chuyển ví: ví thường về 0 trong khi một ví mới giữ ĐÚNG cùng số dư thô (>= 0.05% supply, ghép duy nhất hai chiều)
  được ghi "nghi chuyển sang ví mới ..." thay cho "ĐÃ BÁN SẠCH", và không tính là ví xả lớn (vd baton 29/12 EJW95C -> E6n4E1
  0.4619%; Warren 28/12 4GBrJb -> 8xMv 3.07%).
- Ví nhận nghi chuyển không được tính là ví gom dần, đội gom hay "bên gom" trong cả cửa sổ còn thấy lần chuyển đó;
  nhóm chứa ví này chỉ tính các ví còn lại. Phần tăng do nghi chuyển ví cũng không dùng làm bằng chứng ĐANG ĐƯỢC GOM.
- Ví lớn về 0 (>= 1% supply) bị bỏ khỏi danh sách ví xả lớn vì nghi chuyển ví: dòng Xu hướng và Hành động ghi lưu ý
  theo dõi ví mới ở lượt sau (chỉ thêm chữ, không đổi màu hành động).
- Dòng Hành động: ví thường giảm chưa quá 0.15% supply ghi "ví thường giảm nhẹ trong vùng nhiễu" thay cho "ví thường giảm"
  (chỉ chữ, điều kiện không đổi).

## 1.4.5
- Rủi ro cấu trúc 🔴 Đỏ: khi xu hướng là `KHÔNG THẤY GOM, KHÔNG THẤY XẢ` (như NUB) hoặc `ĐANG ĐƯỢC GOM`, hành động thành
  `🔴 KHÔNG VÀO` kèm lý do rủi ro Đỏ, không còn `🟡 CHƯA NÊN VÀO`. Khi thiếu dữ liệu (lần quét đầu, ảnh chưa đủ, short_pair)
  vẫn `🟡 Tiếp tục quan sát`, có thêm `(lưu ý: rủi ro cấu trúc đang 🔴 Đỏ)`.
- Chặn mua đuổi: trong `ĐANG ĐƯỢC GOM`, nếu giá khoảng mới nhất tăng > 15%, hoặc giá cả cửa sổ tăng > 25% mà khoảng mới nhất
  vẫn tăng (> 0%), thì không ra `🟢 CÓ THỂ CÂN NHẮC VÀO` mà hạ xuống `🟡 CHƯA NÊN VÀO` và ghi mức tăng giá vào dòng Hành động
  (`giá đã tăng mạnh (...), chờ chỉnh để tránh mua đuổi`). Nếu đã vàng vì lý do khác thì vẫn thêm lý do giá này.
- `movement()`: ví/nhóm đang "gom" nhưng số dư hiện tại <= 50% đỉnh cửa sổ thì không còn là "đang gom": khoảng mới nhất
  giảm (`last < 0`) thì xếp "xa" (vd PENGUIN `BmDY` 0.61 -> 5.11 -> 0.85 -> 0.75, khoảng mới nhất -0.097%); khoảng mới nhất
  đứng yên (`last == 0`) thì xếp "yen"; khoảng mới nhất tăng (`last > 0`, đang mua lại) thì vẫn "gom".
  Nhịp chỉnh nhẹ (vd 1.0 -> 2.0 -> 1.9) vẫn "gom".
- Dòng Đội gom: "bên GMGN ghi khác" thành "bên nhãn GMGN cả đời coin ghi khác"; đội >= 2 bên ghi thêm "bên lớn nhất X%";
  nếu bên lớn nhất là 1 ví đơn lẻ chiếm >= 70% đội thì đội gom tối đa "trung bình" và ghi "1 ví đơn lẻ chiếm Y% đội".
- Khối KẾT LUẬN HÀNH ĐỘNG ghi `Rủi ro cấu trúc:` thay cho `Rủi ro:`. Khi chỉ 1 ví lớn bán >= 1.0% làm hành động đỏ mà rủi ro
  cấu trúc không Đỏ, dòng Hành động giải thích thêm. Màu rủi ro Đỏ/Vàng/Xanh không đổi.
- `_usd_signed`: số rất nhỏ không còn in `+$0.`; in `+<$0.01` / `-<$0.01`. Lời/lỗ đã chốt GMGN dưới 1 USD không còn được
  gắn "có lịch sử lời" / "lịch sử lỗ" / "(lời)" / "(lỗ)".
- Chữ "số dư ví thường giảm ròng": chỉ dùng khi giảm quá 0.15% supply (vd NUB cả cửa sổ -0.10% không còn gọi là giảm ròng).
  Chỉ đổi chữ, không đổi `accum_ok` hay màu rủi ro.
- Dữ liệu CHƯA ĐỦ: chỉ khuyên tăng `MAX_PAGES` khi bị cắt ở MAX_PAGES; nếu lệch số liệu (oversupply/undersupply) thì khuyên
  quét lại sau vài phút. Áp dụng cho dòng Hành động khi thiếu dữ liệu và dòng hướng dẫn trong cảnh báo file WALLETS.

## 1.4.4
- Thêm khối **KẾT LUẬN HÀNH ĐỘNG** ở đầu mỗi coin trên console (ngay dưới dòng `📊 <coin>:`), trong file `WALLETS`
  và `FIRST_SCAN` (ngay dưới `KẾT LUẬN NHANH`), và trên Telegram:
  - Tách nhãn rõ `Rủi ro:` (giữ nguyên màu rủi ro Đỏ/Vàng/Xanh hiện có) và `Hành động:` (không làm lẫn màu rủi ro
    với màu hành động; ví dụ `baton` giữ rủi ro 🟢 Xanh, hành động 🟡 CHƯA NÊN VÀO).
  - Bố cục 3 ý chính + dòng lưu ý `Chỉ để tham khảo, không phải tín hiệu mua/bán.`:
    1. `Xu hướng`: `ĐANG ĐƯỢC GOM` / `ĐANG BỊ XẢ` / `KHÔNG THẤY GOM, KHÔNG THẤY XẢ` / `CHƯA RÕ` kèm số liệu đối chiếu.
    2. `Đội gom`: `mạnh` / `trung bình` / `yếu` / `không có đội gom` (hoặc `chưa rõ` khi thiếu dữ liệu nguồn tiền / bundle,
       không ghi "không có đội gom" như thể đã kiểm tra).
    3. `Hành động`: `🟢 CÓ THỂ CÂN NHẮC VÀO` / `🟡 CHƯA NÊN VÀO` / `🔴 NÊN THOÁT HÀNG nếu đang cầm, KHÔNG VÀO`
       (riêng trường hợp chỉ 1 ví lớn xả >= 1.0% supply: `Nếu đang cầm: nên thoát hoặc giảm hàng. Không vào.`).
  - `🟡 Tiếp tục quan sát` chỉ dùng khi thiếu dữ liệu (lần quét đầu, ảnh chụp chưa đủ, hoặc `short_pair` chưa có
    chuỗi ảnh chụp đủ cách nhau >= 2 giờ) và nói rõ thiếu gì, cần quét thêm gì. Nếu `short_pair` nhưng đã có chuỗi
    ảnh chụp cũ cách >= 2 giờ thì dùng chuỗi đó (như v1.4.3 r18).
  - Xét cả ví thật đã bán sạch rời top 50 (giảm >= 1.0% supply trong khoảng mới nhất >= 2 giờ) nhờ tính trực tiếp
    trên hai ảnh cuối của chuỗi trong `analyze_trend`, cùng các nhánh nhóm cùng chủ >= 8% xả, dev+bundle >= 5% xả,
    giá tăng >= 5% nhưng ví thường giảm, và hạng 1–50 giảm kèm ví thường giảm <= -2% ở khoảng mới nhất.
- Sửa nhánh đỏ b1 theo review: khi **đúng một** ví thật bán >= 1.0% supply trong khoảng mới nhất và không có nhánh đỏ nào khác (b2–b5), nếu ví thường **và** hạng 1–50 đều tăng (> 0) ở khoảng mới nhất thì không còn kết luận `ĐANG BỊ XẢ`; kết luận theo `ĐANG ĐƯỢC GOM` hoặc `KHÔNG THẤY GOM, KHÔNG THẤY XẢ` như bình thường, và dòng `Xu hướng` ghi thêm `lưu ý: một ví lớn (<ví>, lần trước hạng #N) đã bán [sạch] -X.XX% supply`. Nếu một trong hai không tăng hoặc thiếu số liệu, hoặc có từ hai ví bán >= 1.0%, thì vẫn đỏ như cũ. Trên 52 ảnh đã lưu chỉ PENGUIN 19/12 19:49 được hạ.
- Không sửa màu rủi ro Đỏ/Vàng/Xanh hay bất kỳ dòng kết luận hiện có nào của v1.4.3.

## 1.4.3

### Vòng 22
- Khi thiếu dữ liệu nguồn tiền / bundle (điều kiện vòng 21 giữ nguyên), bỏ chữ "chưa rõ" lặp và ngoặc lồng:
  - Dòng console "bundle chưa rõ (chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so))" thành
    "bundle chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)". Trường hợp short_pair giữ dạng dấu ":" như vòng 15.
  - Ba dòng chi tiết Dev, Bundle/sniper, Dev + bundle cộng lại: "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu),
    chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)" thành
    "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu; chưa có cặp lần quét ĐỦ dữ liệu để so)". Nếu phần biến động số dư
    không phải "chưa rõ (...)" (đang gom/xả, chưa xét biến động số dư...) thì giữ nguyên phần biến động, không gộp.
  - Giữ đuôi "; 1/1 ví tạo token không còn giữ". Áp dụng ở console, export và Telegram.
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

#### Vòng 22 (bổ sung)
- Dòng console khi short_pair, bundle là "chưa rõ" và phần biến động là
  "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)": "bundle chưa rõ: chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"
  thành "bundle chưa rõ: chưa có cặp lần quét ĐỦ dữ liệu để so" (bỏ "chưa rõ" lặp, giữ dấu ":"). Các biến động
  short_pair khác giữ nguyên. Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

### Vòng 21
- Khi thiếu dữ liệu nguồn tiền / bundle (data_ok=False, ví dụ mẫu Jimothy 23/12 22:58: GMGN bị chặn HTTP 429,
  Helius dự phòng không dò được nguồn nạp), báo cáo ghi như thể đã xét và không thấy dev/bundle/nhóm.
  Chỉ đổi chữ, và chỉ khi data_ok=False:
  - Dòng console "Top 10 ví thật ... | dev 0.0% | bundle 0.0% ... | 0 nhóm cùng chủ": dev/bundle bằng 0 ghi
    "dev chưa rõ" / "bundle chưa rõ"; "0 nhóm cùng chủ" ghi "nhóm cùng chủ chưa rõ".
  - Khối chi tiết (console lần quét đầu, export, Telegram): dòng Dev, Bundle/sniper và Dev + bundle cộng lại có
    "0 ví, cầm 0.00%" đổi thành "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu)"; giữ đuôi
    "; 1/1 ví tạo token không còn giữ". Số khác 0 (đã tìm thấy, ví dụ từ danh sách GMGN đã lưu) giữ nguyên.
  - "Không thấy nhóm ví cùng chủ trong top ví thật." đổi thành "Chưa xét được nhóm ví cùng chủ trong top ví thật
    (nguồn tiền / bundle chưa đủ dữ liệu)."
  - "Ví độc lập" đổi thành "Ví chưa rõ nhóm" ở mục GOM HAY XẢ, dòng tiềm năng và dòng tóm tắt "Ai đang cầm",
    khi data_ok=False và không gộp được nhóm nào. Hai câu chung "Không có nhóm hay ví độc lập nào trong top để xét."
    và "Không thấy nhóm hay ví độc lập nào đang gom (theo ...)." đổi tương tự.
- Khi data_ok=True (kể cả GMGN lỗi nhưng Helius/bộ đệm đủ nguồn nạp) giữ nguyên chữ cũ.
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

### Vòng 20
- Câu mở đầu kết luận của vòng 19 ("Không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" khi khoảng mới
  nhất tăng) bị lặp chữ "nhưng". Đổi "nhưng" thứ hai thành "còn": "Không thấy cờ đỏ, nhưng cả cửa sổ 15/12 20:45 ->
  23/12 14:28 giảm ròng -3.64%, còn khoảng mới nhất 23/12 08:02 -> 14:28 tăng +0.54%." Áp dụng ở console Kết luận,
  export KẾT LUẬN NHANH, KẾT LUẬN và Telegram. Kết luận PENGUIN giữ nguyên.
- Giữ nguyên số ví/nhóm "GMGN ghi khác" ở dòng tóm tắt gom/xả của vòng 19.
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

### Vòng 19
- Kết luận mở đầu bằng "Không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" trong khi khoảng mới nhất
  tăng: mở đầu nói cả hai vế kèm ngày giờ, ví dụ "Không thấy cờ đỏ, nhưng cả cửa sổ 15/12 20:45 -> 23/12 14:28 giảm ròng
  -3.64%, nhưng khoảng mới nhất 23/12 08:02 -> 14:28 tăng +0.54%." (console Kết luận, export KẾT LUẬN NHANH và KẾT LUẬN).
  Khoảng mới nhất không tăng, hoặc lý do Vàng khác (ví dụ PENGUIN "Top 10 ví thật cầm ...") thì giữ nguyên.
- Dòng tóm tắt "Gom hay xả (so sánh số dư giữa các lần quét)", chỉ khi căn cứ là so sánh số dư: cạnh
  "N nhóm cùng chủ đang gom" ghi các nhóm GMGN nói khác kèm nhãn (Warren: "(GMGN ghi khác: đã bán bớt 72.9%, 32.0% và
  41.9%)"); cạnh "M ví đứng riêng trong top đang gom" ghi số ví đứng riêng GMGN nói khác (Warren 12, PENGUIN 9).
  Lệch = cùng quy tắc "hai nguồn lệch nhau" ở mục GOM HAY XẢ.
- Dòng tóm tắt "Nhóm đang gom có tiềm năng không": thêm "theo nhãn GMGN" sau "đang gom" khi gom/xả lấy theo nhãn GMGN
  (lần quét đầu hoặc lần quét trước cách dưới 2 giờ). Khi so sánh số dư thì không thêm.
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

### Vòng 18
- Cảnh báo "⚠️ Hai lần quét chỉ cách X: thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả; gom/xả xem ở
  mục GOM HAY XẢ." (báo cáo và console): khi KHÔNG phải short_pair (đã có chuỗi lần quét cách >= CHAIN_MIN_GAP_HOURS)
  nhưng hai lần quét gần nhất cách < CHAIN_MIN_GAP_HOURS, thêm ở cuối
  " (kết luận và mục GOM HAY XẢ bên dưới dựa trên chuỗi lần quét cách nhau ít nhất 2 giờ)". short_pair giữ câu cũ.
- Kết luận Đỏ/Vàng khi short_pair: trong lý do, cụm trạng thái biến động của dev / dev+bundle / nhóm
  (", đang gom" / ", đang xả" / ", gần như đứng yên") đổi thành
  ", chưa xét biến động số dư (hai lần quét chỉ cách N phút, chưa đủ 2 giờ để kết luận gom hay xả)".
  Lý do chỉ có vì trạng thái biến động ("giá tăng nhưng nhóm lớn đang xả") giữ chữ. Mức màu không đổi.
  Không short_pair thì giữ nguyên.
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

### Vòng 17
- Kết luận Xanh khi hai lần quét sát nhau (short_pair: chưa có cặp cách >= CHAIN_MIN_GAP_HOURS): không còn ghi
  "ví độc lập đang gom" ("gom" đó chỉ tính từ khoảng ngắn); dùng câu của nhánh else như baton:
  "không thấy nhóm cùng chủ cầm từ 8% tổng cung trở lên; top 10 ví thật cầm X%, dev Y%, bundle Z%".
  Không short_pair thì giữ "ví độc lập đang gom". Mức màu không đổi.
- Cảnh báo "⚠️ Hai lần quét chỉ cách X: thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả; gom/xả xem ở
  mục GOM HAY XẢ." (báo cáo và console) hiện khi hai lần quét gần nhất cách < CHAIN_MIN_GAP_HOURS (2 giờ),
  trước chỉ khi < 10 phút. Cách >= 2 giờ thì không có cảnh báo.
- Khối TỔNG KẾT: "chênh lệch ví thường", "Ví nghi pool/CEX (... tách riêng)", "Ví pool/hạ tầng đã loại" dùng
  fmt_signed_pct_change: giá trị khác 0 nhưng làm tròn thành 0.0000 thì hiện thêm chữ số (testicle: ví nghi pool/CEX
  +0.00000003% supply). Giá trị 0 thật và giá trị bình thường giữ nguyên.
- Chỉ đổi chữ và hiển thị; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng không đổi.

### Vòng 16
- Phần trăm thay đổi của từng ví (báo cáo: dòng Tăng/Giảm/Đổi, ví gom dần; console và Telegram: danh sách ví tăng/giảm số dư):
  thay đổi khác 0 nhưng làm tròn 4 chữ số thành 0.0000 thì hiện thêm chữ số thập phân tới khi thấy giá trị khác 0
  (tối đa 10 chữ số); vẫn quá nhỏ thì ghi "+<0.000001%" / "-<0.000001%". Giá trị 0 thật giữ "+0.0000%".
  Ví dụ baton: "5fz6ZM...LV8w +0.00001% supply", "F5NrBg...wrPe -<0.000001% supply".
- Báo cáo, dòng tổng kết: "tổng giảm" bằng 0 thật ghi "0.0000%" không dấu (trước là "+0.0000%"); khác 0 nhưng làm tròn
  thành 0.0000 thì hiện thêm chữ số như trên.
- "số dư đổi X% qua N lần quét" (dòng bundle trên console và các dòng nhóm trong báo cáo khi hai lần quét sát nhau):
  X khác 0 nhưng làm tròn 2 chữ số thành 0.00 thì hiện thêm chữ số; bằng 0 thật giữ nguyên.
- Chỉ đổi cách hiển thị số; mức Đỏ/Vàng/Xanh, gom/xả, tiềm năng, ngưỡng và chữ không đổi.

### Vòng 15
- Danh sách ví thay đổi giữa hai lần quét gần nhất: khi cặp đó cách < CHAIN_MIN_GAP_HOURS (2 giờ), dù có short_pair hay không,
  console, Telegram, tiêu đề và động từ mục TOP VÍ trong báo cáo dùng nhãn "Số dư tăng/giảm (X phút, chưa đủ 2 giờ để gọi là gom/xả)"
  và "Tăng"/"Giảm" như vòng 14. Cặp cách >= 2 giờ giữ "Gom"/"Xả"; không biết khoảng cách thì như vòng 14.
- Cảnh báo hai lần quét cách nhau < 10 phút (báo cáo và console): "⚠️ Hai lần quét chỉ cách X phút: thay đổi số dư trong khoảng này
  chưa đủ để kết luận gom hay xả; gom/xả xem ở mục GOM HAY XẢ." thay cho "...cách nhau rất ngắn nên gần như không có biến động thật...".
- Dòng bundle trên console khi short_pair: "bundle 1.9%: chưa xét biến động số dư (...)" (bỏ ngoặc ngoài, hết ngoặc lồng).
- Dòng ví trong báo cáo: thay đổi khác 0 nhưng làm tròn 2 chữ số thành 0.00 thì hiện thêm chữ số thập phân
  (ví dụ baton F5NrBg: "Tăng: +0.000003 baton | Trước: 0.000112 -> Nay: 0.000115"). Không bỏ ví, không đổi thứ tự.
- Tiêu đề chung "DANH SÁCH VÍ GOM/XẢ" giữ nguyên.
- Chỉ đổi chữ và cách hiển thị số; mức Đỏ/Vàng/Xanh, gom/xả và tiềm năng không đổi.

### Vòng 14
- Quét lại sát nhau (short_pair): console và Telegram đổi "Gom:"/"Xả:" thành "Số dư tăng (X phút, chưa đủ 2 giờ để gọi là gom):"/
  "Số dư giảm (X phút, chưa đủ 2 giờ để gọi là xả):"; dòng bundle trên console dùng cùng cách nói như báo cáo
  "chưa xét biến động số dư (hai lần quét chỉ cách X phút, chưa đủ 2 giờ để kết luận gom hay xả; ...)".
- Quét lại sát nhau: trong file báo cáo, "[TOP VÍ GOM MẠNH (ACCUMULATING)]"/"[TOP VÍ XẢ MẠNH (DISTRIBUTING)]" đổi thành
  "[VÍ TĂNG SỐ DƯ NHIỀU NHẤT trong X phút - chưa đủ 2 giờ để gọi là gom]"/"[VÍ GIẢM SỐ DƯ NHIỀU NHẤT trong X phút - chưa đủ 2 giờ để gọi là xả]",
  và "Gom thêm"/"Xả bớt" đổi thành "Tăng"/"Giảm".
- Khi đã có cặp cách nhau >= 2 giờ: giữ nguyên chữ cũ.
- Câu xu hướng: "hiện có N." đổi thành "hiện có N ảnh chụp trong chuỗi cách nhau ít nhất 2 giờ (các lần quét sát nhau không tính)."
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, gom/xả và tiềm năng không đổi.

### Vòng 13
- Kết luận xanh: "không thấy nhóm lớn cùng chủ" đổi thành "không thấy nhóm cùng chủ cầm từ 8% tổng cung trở lên"
  (ngưỡng lấy từ VERDICT_YELLOW_GROUP_PCT), vì báo cáo vẫn liệt kê các nhóm cùng chủ nhỏ hơn.
- Quét lại sát nhau: khối "AI THẬT SỰ ĐANG CẦM COIN" không còn ghi "gần như đứng yên (... ) [khoảng ngắn giữa hai lần quét sát nhau]";
  ghi "chưa xét biến động số dư (hai lần quét chỉ cách X phút, chưa đủ 2 giờ để kết luận gom hay xả; số dư đổi +0.00% qua 2 lần quét)".
- Tiềm năng: "đã giảm X% so với đỉnh trong N lần quét đã lưu" đổi thành "... trong N ảnh chụp ĐỦ dữ liệu đã lưu (kể cả các lần quét sát nhau)".
- Kết luận vàng vì số dư ví thường giảm ròng: khi có số cả cửa sổ, ghi "số dư ví thường giảm ròng theo cả cửa sổ"
  (khoảng mới nhất có thể tăng nhẹ). Không có số cả cửa sổ thì giữ câu cũ.
- Chỉ đổi chữ; mức Đỏ/Vàng/Xanh, số liệu gom/xả và tiềm năng không đổi.

### Vòng 12
- Quét lại quá sát lần trước: khi có từ 2 lần quét ĐỦ nhưng chưa có cặp cách nhau ít nhất CHAIN_MIN_GAP_HOURS (2 giờ),
  phần gom/xả và tiềm năng nhóm đang gom nay dùng nhãn GMGN như lần quét đầu, thay vì so số dư của hai lần quét sát nhau
  (gần như mọi ví "đứng yên" nên báo "không thấy nhóm đang gom"). Có dòng: "Lần quét trước chỉ cách X phút, chưa đủ 2 giờ
  để so sánh số dư; gom/xả dưới đây theo số liệu GMGN (như lần quét đầu)." Biến động nhóm ở khối "AI THẬT SỰ ĐANG CẦM COIN"
  vẫn hiện, kèm "[khoảng ngắn giữa hai lần quét sát nhau]". Câu kết luận bỏ phần "Nhóm/ví lớn đang gom: không thấy.
  Số dư ví thường ... (cả cửa sổ X -> X ...)" trong trường hợp này. Mức Đỏ/Vàng/Xanh không đổi.
- Khối xu hướng: khi chuỗi chỉ có ảnh hiện tại, không in "Cả cửa sổ X -> X (dưới 1 phút)"; ghi "Cả cửa sổ: chưa đủ lần quét
  ĐỦ dữ liệu cách nhau ít nhất 2 giờ để so sánh."
- Khi đã có cặp cách nhau >= 2 giờ: giữ nguyên, so sánh số dư là căn cứ chính.
- Dòng tiêu đề "TOKEN: ..." dùng đúng màu của kết luận đang in (trước đây luôn 🟢).
- Lời/lỗ đã chốt khác 0 nhưng làm tròn thành 0 nay ghi số lẻ, ví dụ "-$0.16 (lỗ)" thay vì "-$0 (lỗ)".
- Nhóm "đang gom"/"đang xả" qua từ 3 lần quét mà khoảng mới nhất đi ngược chiều: ghi "(tính qua cả chuỗi: ...)".

### Vòng 11
- Câu "Không bật cảnh báo xả (giá chưa tăng đủ ngưỡng hoặc số dư ví thường không giảm ròng)." nay ghi đúng lý do của
  khoảng mới nhất, theo cùng điều kiện với cảnh báo xả (giá tăng >= DIST_PRICE_RISE_PCT VÀ số dư ví thường giảm ròng).
  Ví dụ: "Không bật cảnh báo xả: giá khoảng mới nhất thay đổi -1.96%, chưa tăng đủ ngưỡng 5% (cảnh báo xả cần giá tăng đủ
  ngưỡng VÀ số dư ví thường giảm ròng). Số dư ví thường khoảng này: -0.27% supply." Điều kiện bật cảnh báo không đổi.
- Tiềm năng: ví/nhóm "chưa đủ dữ liệu" vì ít giao dịch trong 30 ngày và GMGN không có tỷ lệ thắng, nhưng GMGN có lời/lỗ
  đã chốt khác 0, nay hiện nhãn theo lời/lỗ đã chốt (âm: "lịch sử lỗ", dương: "có lịch sử lời", lẫn lộn: "lịch sử nghiêng
  về lời/lỗ"). Chỉ đổi nhãn hiển thị; trạng thái dùng cho kết luận giữ nguyên nên mức Đỏ/Vàng/Xanh không đổi. Lời/lỗ đã
  chốt bằng 0 hoặc không có: vẫn "chưa đủ dữ liệu".
- Nhãn GMGN: khi "đã chuyển đi" > 100% lượng đã mua (ví chủ yếu nhận chuyển vào), phần trăm được so với lượng đã mua cộng
  nhận chuyển vào, ví dụ "(48% lượng đã mua cộng nhận chuyển vào)"; nếu vẫn > 100% thì bỏ phần trăm. Nhãn gom/xả không đổi.

### Vòng 10
- Cảnh báo khi ảnh chụp CHƯA ĐỦ: "Sẽ KHÔNG xếp hạng gom/xả." đổi thành "Sẽ KHÔNG xếp hạng TOP VÍ GOM/XẢ giữa các lần quét." để không bị hiểu là không có nhãn gom/xả theo GMGN. Chỉ đổi chữ.

### Vòng 9

- **Lưu ý khi dữ liệu holder CHƯA ĐỦ.** Nếu ảnh chụp hiện tại chưa đủ (bị cắt ở MAX_PAGES, dừng sớm, thiếu hoặc vượt tổng cung),
  báo cáo thêm một dòng ngay trước mục [GOM HAY XẢ]: "Lưu ý: dữ liệu holder CHƯA ĐỦ (<lý do>); % và nhãn dưới đây tính trên
  phần đã quét." Lý do lấy từ `describe_incomplete`. Áp dụng ở mọi nơi in khối nhóm ví: màn hình lần quét đầu, file
  FIRST_SCAN và báo cáo đối soát. Ảnh chụp đủ dữ liệu thì không có dòng này. Chỉ đổi hiển thị; kết luận và nhãn không đổi.

### Vòng 8

- **Lần quét đầu in và lưu đủ báo cáo.** Trước đây lần quét đầu chỉ in dòng kết luận ngắn và khối an toàn hợp đồng,
  rồi trả về không có gì, nên các mục [GOM HAY XẢ], [TIỀM NĂNG NHÓM ĐANG GOM] và [TÓM TẮT] không hiện và không được lưu,
  dù README ghi có nhãn ngay từ lần quét đầu. Nay lần quét đầu in thêm khối nhóm ví đầy đủ ([AI THẬT SỰ ĐANG CẦM COIN],
  [GOM HAY XẢ], [TIỀM NĂNG NHÓM ĐANG GOM], [TÓM TẮT]) trước khối an toàn hợp đồng, cùng thứ tự như báo cáo đầy đủ,
  và lưu vào `wallet_exports/FIRST_SCAN_<thời gian>.txt` bằng đường xuất riêng (không dùng báo cáo đối soát).
  Vẫn giữ dòng "Đây là mốc đầu tiên...". Kết luận Đỏ/Vàng/Xanh không đổi.
- **Thiếu danh sách GMGN thì ghi rõ thiếu dữ liệu.** Khi chưa có cặp lần quét để so và không có danh sách holder GMGN
  (lần này hay đã lưu), mục tiềm năng ghi "Chưa xác định được nhóm hay ví nào đang gom: GMGN không trả danh sách holder
  nên nhãn gom/xả đều là chưa rõ." và dòng tóm tắt thứ 3 ghi "chưa xác định được ai đang gom (không có nhãn GMGN) nên
  chưa đánh giá.", thay cho "Không thấy nhóm hay ví độc lập nào đang gom" / "không thấy nhóm đang gom nên chưa đánh giá".
  Khi có danh sách GMGN, câu cũ giữ nguyên. Chỉ đổi chữ hiển thị.

Phân tích holder ngay từ lần quét đầu: gom hay xả, và tiềm năng của nhóm đang gom. Chỉ để tham khảo. Không thêm credit Helius
(dùng phản hồi GMGN token_holders mà chương trình đã tải sẵn).

- **Nhãn gom/xả theo GMGN** cho từng ví thật và từng nhóm cùng chủ có trong danh sách GMGN: "nhận chuyển vào, không tự mua"
  (mua = 0 nhưng nhận chuyển vào > 0; không bao giờ gọi là gom), "đã bán bớt" (sell_amount_percentage >= 0.10, tức 10%; GMGN trả
  dạng phân số 0..1), "đã mua rồi chuyển bớt đi" (bán < 10% nhưng chuyển đi >= 30% lượng đã mua; luôn ghi kèm
  "đã chuyển đi X% lượng đã mua", giữ chữ "chuyển", không gọi là "xả" trừ khi số dư giữa các lần quét giảm), "mua thêm",
  "đã mua và chưa bán", "chưa rõ". Nhóm: cộng số liệu các thành viên có trong danh sách; nếu chỉ có một phần thì ghi
  "GMGN có k/n ví của nhóm". Danh sách GMGN đã lưu chỉ có 50 dòng dù URL xin limit=100, nên báo cáo ghi
  "ngoài danh sách GMGN (N ví đầu)" theo số dòng thực nhận; ví ngoài danh sách là "chưa rõ".
- Khi có từ 2 lần quét ĐỦ dữ liệu, so sánh số dư giữa các lần quét vẫn là căn cứ chính; nhãn GMGN ghi bên cạnh để đối chiếu,
  lệch nhau thì hiện cả hai. Nhãn GMGN không đổi mức Đỏ/Vàng/Xanh.
- **Tiềm năng nhóm đang gom**: mỗi nhóm hoặc ví đứng riêng đang gom (theo so sánh số dư, hoặc theo nhãn GMGN khi chưa có cặp
  lần quét) có một dòng: có lịch sử lời / có dấu hiệu chuyên xả / lịch sử lẫn lộn / chưa đủ dữ liệu, kèm số liệu GMGN 30 ngày,
  thời gian đã giữ coin này và % đã bán trên coin này. Lịch sử GMGN được tra cho nhóm/ví đang gom trước, rồi mới tới các nhóm
  lớn nhất; TRACK_MAX_LOOKUPS vẫn là 12. Khi thiếu lịch sử, báo cáo ghi lý do.
- **Lịch sử lỗ rõ**: nhóm có số liệu GMGN, không ví nào lời và tổng lời/lỗ đã chốt âm, trước đây ghi "lịch sử lẫn lộn"
  (vì một ví chỉ bị coi là "lỗ" khi tỷ lệ thắng < 30%). Nay có trạng thái riêng "lo", ghi "lịch sử lỗ" kèm số. Trạng thái này không dùng trong bất kỳ quy tắc kết luận nào,
  nên mức Đỏ/Vàng/Xanh giữ đúng như 1.4.2.
- **Kết luận nói riêng hai lớp**: câu kết luận thêm "Nhóm/ví lớn đang gom: ..." và "Số dư ví thường giảm ròng/không giảm ròng
  (cả cửa sổ <ngày>: ...; khoảng mới nhất <ngày>: ...)", thay vì chỉ nói số dư ví thường giảm. Nhận định xu hướng không còn
  câu "không đưa nhận định gom dù có vài ví riêng lẻ tăng số dư"; nó nói ví lớn đang gom và phần còn lại đang giảm, kèm số
  cả cửa sổ và khoảng mới nhất có ngày. Mức Đỏ/Vàng/Xanh giữ nguyên quy tắc cũ.
- **Ví bị loại**: xét PDA trước danh sách loại trừ, nên khối nhóm ví và khối v1.4.2 chia số ví bị loại giống nhau
  (trước đây Warren 187 PDA + 87 pool so với 194 + 80). Tổng số ví bị loại không đổi.
- **3 dòng tóm tắt** cuối khối: ai đang cầm, gom hay xả, nhóm đang gom có tiềm năng không, kèm "(tham khảo, không phải tín hiệu mua)".
- Không có cài đặt mới. Test mới: tests/test_v143.py.

## 1.4.2

### 1.4.2 review fixes (r2)

- **Mint/freeze authority as an object.** Some RugCheck reports put an account-info object (lamports, owner, data...) in the
  top-level `mintAuthority` / `freezeAuthority`; the real address is in `token.mintAuthority` / `token.freezeAuthority`.
  The address is now read from there: null = revoked, an address = active, absent or unusable = "chưa kiểm tra được"
  (verdict unchanged). The object is never printed. Before this fix such a token was shown as active but printed the object.
- **defaultAccountState.** Reads `state` (RugCheck format, e.g. `{"state": 1}`), falling back to `accountState`, and explains
  the value (0 = uninitialized, 1 = initialized, 2 = frozen). Unknown values are no longer printed as "None".
- **Worst-case credit estimate** for the program-owner check now uses ceil(`PROGRAM_OWNER_TOP` / 100) calls per token
  (up to 10 when `PROGRAM_OWNER_TOP=1000`), only when the block and the check are enabled.
- README.vi.md and README.md: removed a stray backtick in the `CHECK_PROGRAM_OWNERS` row.
- 6 new tests. Suite: 260 passed.


More useful results per credit. Reference only, not a buy signal. Code only; no data.

- **Contract safety block** from the RugCheck report already fetched (no second call, 0 Helius credits): mint and freeze
  authority (active -> red; missing field or RugCheck failure -> "chưa kiểm tra được", conclusion unchanged); LP locked of the
  largest reliable pool (`pump_fun_amm`, `raydium_cpmm`, `raydium_clmm`), falling back to the largest reliable pool holding at
  least 10% of liquidity when the largest pool is another type, otherwise "chưa xác định được LP khóa"; under 50% locked -> yellow,
  never red. Token-2022: non-zero transfer fee -> yellow with the fee shown; permanentDelegate -> red; transferHook,
  pausableConfig and defaultAccountState shown when set. RugCheck score and risk names for reference.
- **0.3%–1% supply band** of real wallets: wallet count, total %, clusters of 3+ wallets within 1% of the cluster's largest
  balance; clusters together holding >= `BAND_YELLOW_PCT` (8%) -> yellow. A large band alone is never red.
- **Top 20 and top 50 real wallets** shown next to top 10 (display only).
- **RugCheck insider networks**: fetches the public insider graph and sums members' current balances from this scan,
  deduplicated across networks. If the graph is unavailable, only the network count is shown with a note that RugCheck data may
  be stale. RugCheck's recorded holding is never shown as the current %.
- **Program-owned accounts**: optional `getMultipleAccounts` on the `PROGRAM_OWNER_TOP` (200) largest owners (`2 credits per
  token, counted in the credit estimate). Owner accounts owned by a program other than the System Program are labelled
  "do chương trình sở hữu", removed from real wallets (group analysis too) and listed separately. Missing accounts are not
  vaults. `CHECK_PROGRAM_OWNERS=0` turns it off; on failure the scan continues and says it could not be checked.
- New flags are merged into the conclusion and the "KẾT LUẬN NHANH" line; the level can only stay or become more severe.
- New settings: `INSIGHTS_ENABLED`, `CHECK_PROGRAM_OWNERS`, `PROGRAM_OWNER_TOP`, `INSIDER_GRAPH`, `BAND_YELLOW_PCT`.
- 29 new tests (offline, synthetic addresses only). Suite: 254 passed. The shared fake HTTP session in the tests answers the
  two new calls with an error unless a test provides a response, so older queued responses are not consumed.

## 1.4.1

Fixes found after a real run (a large token's scan was thrown away, and one report contradicted itself). Code only; no data.

- **Duplicate token accounts.** A token account is now counted once even if Helius returns it on more than one page.
  Snapshots record `unique_accounts`, `duplicate_accounts`, `duplicate_conflicts` (same address, different balance;
  the first one is kept) and `pagination` (`page` or `cursor`). The console prints how many duplicates were dropped.
- **Pagination.** The first call is unchanged (`page=1`). If Helius returns a `cursor`, the next calls follow the cursor
  (keyset paging, which does not shift or repeat on unsorted data); otherwise `page=2,3,...` as before. A full page with no
  new account, or a repeated cursor, stops the scan and marks it incomplete instead of looping until `MAX_PAGES`.
- **Holders add up to more than the supply.** The scan is no longer discarded. After removing duplicates, if the total is still
  above the supply the snapshot is saved with `complete: false`, `incomplete_reason`, `oversupply_pct`, a clear Vietnamese
  warning is printed and a small `diagnostic_oversupply_<time>.json` (public addresses and totals only) is written next to it.
  Incomplete snapshots are never ranked as accumulating/distributing and are left out of the multi-scan trend.
- **Conclusion line.** The green "independent wallets are accumulating" line is now yellow ("no red flag seen, but ordinary
  holders' balance is falling net") when the ordinary-holder net change is negative (same rule as the trend paragraph).
- **Tiny percentages.** A positive value below 0.005% shows as `<0.01%` (for example "almost sold out - <0.01% of the old
  balance left") instead of `0.00%`.
- **Holders add up to less than the supply (cross-review fix).** Misaligned pages can skip accounts while the last page still
  looks short. Every scan now stores `coverage` = holders' total ÷ supply; below `COVERAGE_MIN` (default 0.995) the snapshot is
  saved as incomplete with `incomplete_reason` `undersupply` and `undersupply_pct`, plus a diagnostic file (not for plain
  `MAX_PAGES` cuts). Over-supply now has a small tolerance, `OVERSUPPLY_TOL_PCT` (default 0.1).
- **Previous scan for comparison.** When the current scan is complete, the newest *complete* snapshot is used as "previous";
  the newest valid one only if there is no complete snapshot.
- **Paging modes and stops.** `HELIUS_PAGINATION=auto|page|cursor` (default `auto`). In `cursor` mode the first call has no
  `page`; if Helius returns no cursor the scan switches to page numbers and records it. In page mode one all-duplicate page is
  allowed; two in a row stop the scan. Snapshots record `pagination`, `pagination_stop`, `pagination_switched_to_page`;
  the console prints the mode, and early stops no longer blame `MAX_PAGES`.
- Duplicates with a different owner also count as conflicts; accounts without an address are counted
  (`accounts_without_address`) and warned about; only the newest `KEEP_DIAGNOSTICS` (default 10) diagnostic files are kept per token.
- `VERDICT_NET_TOL` (default 0): how far ordinary holders must fall before the green "accumulating" line turns yellow.
- 40 new tests (offline, fake addresses only). Suite: 225 passed. Old test fixtures do not model 100% of the supply, so the
  test configuration turns the coverage check off by default; the new tests turn it on.

## 1.4.0

Who really holds the coin: real-holder view, same-owner groups, group track record, dev/bundle split and a red/yellow/green line.

### v1.4.3 vòng 3
- Thứ tự tra lịch sử GMGN: nhóm đang gom → các nhóm khác → ví đứng riêng đang gom (theo % cầm) → phần còn lại. TRACK_MAX_LOOKUPS vẫn 12.
- Mục tiềm năng luôn liệt kê mọi nhóm đang gom trước; ví đứng riêng đang gom tối đa 10 dòng rồi tóm tắt phần còn lại.
- Tiềm năng thêm hành vi trên chính coin này từ các lần quét đã lưu: thời gian giữ (từ start_holding_at, hoặc "ít nhất" từ lần quét đầu tiên còn giữ) và % giảm so với đỉnh; nhận xét chỉ khi rõ ("giữ lâu, chưa bán", "đã bán bớt X% từ đỉnh"). Thiếu lịch sử lời/lỗ vẫn ghi "chưa đủ dữ liệu".
- Lưu danh sách holder GMGN đã dùng để gắn nhãn vào holder_data/<token>/gmgn_holders_latest.json (chỉ các trường cần); nếu lần quét sau GMGN không trả danh sách thì dùng danh sách đã lưu và ghi rõ. holder_data/ đã nằm trong .gitignore.

### v1.4.3 vòng 4
- Nhãn mới "chủ yếu nhận chuyển vào": lượng nhận chuyển vào >= lượng tự mua (và > 0); hiện cả hai lượng; không tính là gom theo nhãn GMGN. Áp dụng cả cho nhóm (tổng).
- Nhóm mà GMGN không có đủ ví: "GMGN chỉ có k/n ví: chưa đủ để gắn nhãn nhóm"; không dùng nhãn một phần, không tính là lệch nguồn.
- Lịch sử GMGN 30 ngày in lời/lỗ đã chốt từng ví; khi thiếu tỷ lệ thắng ghi "GMGN không có tỷ lệ thắng, nên xét lời/lỗ theo lời/lỗ đã chốt". Ở phần tiềm năng, khi thiếu tỷ lệ thắng thì xét theo lời/lỗ đã chốt. Không dùng cho kết luận.
- Không ghi "chưa bán" khi GMGN ghi đã bán >= 10% trên coin này.
- Thời gian giữ ghi nguồn: "giữ N ngày (theo GMGN)" hoặc "giữ ít nhất N ngày (từ lần quét đã lưu đầu tiên)".
- "hạng 1–50 tăng" -> "các ví đang ở hạng 1–50 tăng".
- Tóm tắt tiềm năng thêm một câu cho mỗi nhóm đang gom.
- Danh sách GMGN đã lưu: ghi ngày lưu, cảnh báo nếu cũ hơn 24 giờ, không dùng nếu cũ hơn 7 ngày.

### v1.4.3 vòng 5
- Nhãn lịch sử hiển thị dùng chung một căn cứ ở phần nhóm cũ, tiềm năng và tóm tắt: khi GMGN không có tỷ lệ thắng và trạng thái là "lẫn lộn", xét theo lời/lỗ đã chốt từng ví (mọi ví đều lời và tổng dương -> "có lịch sử lời"). Lưu ở display_status; track["status"] giữ nguyên làm đầu vào kết luận Đỏ/Vàng/Xanh.

### v1.4.3 vòng 6
- flow_label: đã bán >= 10% xét trước các quy tắc nhận chuyển vào; "chủ yếu nhận chuyển vào" và "nhận chuyển vào, không tự mua" chỉ khi đã bán < 10%. Nhãn "đã bán bớt" kèm lượng nhận chuyển vào nếu có.
- Danh sách GMGN đã lưu không có ngày lưu: coi như quá cũ, không dùng, ghi rõ.
- Câu tiềm năng nhóm lẫn lộn: nói bên nào lớn hơn ("lịch sử nghiêng về lời/lỗ: ... so với ...").
- Dòng tóm tắt gom/xả thêm câu xu hướng chung dùng lại dữ kiện của kết luận.

### v1.4.3 vòng 7
- Chữ hiển thị của lịch sử "lẫn lộn" tính một lần (lean_label): "lịch sử nghiêng về lời/lỗ" khi tổng lời và tổng lỗ khác nhau; dùng ở phần nhóm cũ, tiềm năng, câu tóm tắt từng nhóm và dòng đếm tóm tắt. Chỉ đổi chữ, không đổi đầu vào kết luận.
