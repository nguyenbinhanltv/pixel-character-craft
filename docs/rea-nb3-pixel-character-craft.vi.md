# REA: nb3-pixel-character-craft

[English](rea-nb3-pixel-character-craft.md) · **Tiếng Việt**

- **Nguồn:** <https://github.com/cayden970207/nb3-pixel-character-craft>, commit `519beae` (18/12/2026), đọc ngày 23/12/2026.
- **Phạm vi:** toàn bộ `SKILL.md`, README, 2 file references, 6 script Python, viewer, các file JSON, 11 commit, 3 issue và 1 PR đang mở. Ảnh chỉ xem một số mẫu.
- **Cách kiểm chứng:** chạy lại các script trên bản sao, đưa chính pose card của repo gốc qua extractor của nó, rồi làm hỏng có chủ đích (JPEG, lệch, trôi lưới, nền trong suốt).
- **Chưa làm:** gọi image model thật. Chất lượng ảnh mới từ model là `[UNVERIFIED]`.

## Repo gốc làm gì

Một image model vẽ nhân vật đè lên các "pose card" (người mẫu xám trên nền magenta). Script Python lấy mẫu ảnh trả về thành pixel thật, lật để có đủ hướng rồi ghép sprite sheet.

```text
chọn style -> vẽ nhân vật gốc (ref1) -> vẽ đè lên pose card (ref2) -> lấy mẫu pixel -> lật và ghép sheet -> QC
```

| Thành phần | Kích thước | Nội dung |
|---|---|---|
| `SKILL.md` | 18 KB | quy trình, lẫn release notes và quảng bá |
| `references/` | 26 KB | 10 mẫu prompt, hướng dẫn import engine |
| `tools/` | 6 script, khoảng 3.600 dòng | sinh mannequin, extract, ổn định khung, ghép sheet |
| `mannequins/` | 6,8 MB | pose card dựng sẵn |
| `starters/`, `samples/` | 8,5 MB | style mẫu, ảnh trình diễn |
| `viewer/` | 84 KB | trang xem animation, giao diện tiếng Trung |

## Năng lực cốt lõi

1. **Pose card quyết định chuyển động.** Model chỉ "mặc đồ" cho người mẫu nên dáng đi không phụ thuộc vào prompt. Đây là ý hay nhất của repo.
2. **Rig 3D nhỏ viết bằng NumPy**, chạy lại cho kết quả giống từng pixel, có rig bốn chân chỉnh được bằng slider.
3. **Lấy mẫu theo lưới ảo.** Với layout 2x4 trên ảnh sạch, kết quả trùng khớp từng pixel.
4. **Lật hướng**: vẽ 5 hướng ra 8, vẽ 3 hướng ra 4.
5. **Pilot gate**: duyệt một hướng trước khi tốn tiền vẽ các hướng còn lại.

## Giả định ngầm

| Giả định | Thực tế |
|---|---|
| Agent gọi được Nano Banana 3 | Không có model ID, lệnh gọi hay bước kiểm tra. Claude Code không có sẵn công cụ sinh ảnh; Codex có nhưng không chọn được size. |
| Máy có `uv` và có mạng | Máy này không có `uv`. Codex mặc định chặn mạng. |
| Ảnh trả về đúng tỉ lệ, nền magenta đặc | Model có thể trả PNG trong suốt, JPEG hoặc tỉ lệ khác. |
| Ghi được vào thư mục skill | Cả hai agent đều bảo vệ thư mục này. |
| Nhân vật đối xứng | Lật ảnh làm vũ khí, sẹo và hướng sáng đổi bên. |
| Nhân vật không mặc hồng hoặc tím | Bộ tách nền xóa luôn các màu đó. |

## Failure modes

Mức A: tự tái hiện được. Mức B: thấy khi đọc code hoặc do agent audit chạy.

| # | Lỗi | Bằng chứng | Mức |
|---|---|---|---|
| 1 | Cú nhảy side-view bị ép xuống đất | `extract_nb3_strip.py:580` ghim điểm thấp nhất của mỗi frame vào `foot_y`; hàng chân 58/55/53/58 thành 59/59/59/59 | A |
| 2 | Pose card hành động sai kích thước | Card vẽ trên lưới 128x72, extractor đọc theo 160x90; người cao 43 px thành 54 px | A |
| 3 | Đường 1x4 làm lệch frame | Dòng 269-276 căn lại từng frame theo thân; lệch ngang tới 6 px trong khi `leak` báo 0 | A |
| 4 | PNG trong suốt thành khối đen | `convert("RGB")` bỏ kênh alpha; exit 0, `leak` 0 | A |
| 5 | Áo hồng, tím bị xóa | Dòng 54 và 147; đổi tay chân người mẫu sang hồng `#FF69B4` làm mất 35% pixel, `leak` 0 | A |
| 6 | QC không đáng tin | 16/19 kiểu làm hỏng cố ý vẫn qua; 10/32 mẫu của chính repo lại trượt | B |
| 7 | Một frame trống làm QC crash | `stabilize_strip.py:97`, `IndexError`; tiêu đề PR 1 đang mở cũng nhắc tới lỗi này | A |
| 8 | Hướng lật bị lệch nửa chu kỳ bước | Lật đổi chân trái và phải, nhưng thứ tự frame giữ nguyên; nhân vật "đổi chân" khi quay đầu. Độ khớp với hướng vẽ thật là 0,79 đến 0,85; dịch 4 frame thì đạt 1,00 | A |
| 9 | Walk, run, idle ghi đè nhau | Tên file không có tên động tác | B |
| 10 | Ô 64 px quá chật | Người mẫu studio đứng cao tới sát mép, không còn chỗ cho tóc hay mũ | A |
| 11 | Generator chỉ chạy trên macOS | `build_mannequin_library.py:728` gọi cứng font STHeiti | B |

Các nguồn cũng lệch nhau: `foot_y` của `side_chibi_64` là 58 trong script sinh mannequin nhưng 59 trong extractor và tài liệu, số archetype và starter khác nhau giữa các đoạn, một lệnh ví dụ trong README báo lỗi (`--tail curly_loop`).

Repo gốc **không có** combat, luồng turnaround, hướng dẫn cài đúng chỗ cho Claude Code, hay file xuất cho engine.

## Đo trên ảnh có sẵn

Repo gốc có 4 ảnh thiết kế khổ lớn (`samples/styles/ref1_*.png` và `samples/modern_boy/ref1_modern_boy.png`, 1344x756). Lưới pixel của chúng rất đều: đúng 5,25 px cho mỗi pixel art, tức 256x144.

- Với đúng lưới này, extractor mới khôi phục hình khối gần như hoàn toàn (IoU từ 0,9997), dưới 0,2% pixel lệch màu rõ.
- Với lưới sai, độ mờ đo được là khoảng 0,8 thay vì 0,1. QC mới dùng chính khoảng cách này để phát hiện ảnh không khớp lưới.
- Vì ảnh 5,25 px vẫn đọc tốt, ngưỡng tối thiểu của skill mới là 5 px cho mỗi pixel art.

## Bài học từ git history

- `--lock-head` được khuyên dùng rồi bị hạ cấp sau 8 giờ vì đầu cứng như "đầu gà".
- Nhún đối xứng bật mặc định rồi tắt, vì nó nhấc cả chân đang trụ.
- Hai lần gọi 4 frame được thay bằng một lần 8 frame, vừa rẻ hơn vừa bớt lệch giữa hai nửa.
- Người mẫu studio được phóng to, nhưng card hành động và phần lớn ảnh mẫu không được làm lại.

Kết luận: không sửa chuyển động sau khi vẽ, và mọi con số phải có đúng một nguồn.

## Giữ, nâng cấp, loại bỏ

| Quyết định | Nội dung |
|---|---|
| **Giữ** | Ý tưởng pose card; toán của rig (khi chuyển sang, hình khối trùng 1.152/1.152 frame người; frame thú trùng từng pixel 768/768); lật hướng; pilot gate; mã màu tay chân; các quy tắc prompt đã rút ra từ lỗi thật |
| **Nâng cấp** | Bốn extractor thành một; QC so với đúng người mẫu của từng frame; card sinh khi cần, kèm file mô tả lưới; 10 mẫu prompt còn 2 cộng 1 khối luật chung; chọn màu nền theo nhân vật; đọc alpha; sửa pha khi lật; idle không còn nhấc chân khỏi đất (nên 336/384 frame idle nay khác bản gốc, walk và run vẫn trùng) |
| **Làm mới** | Combat, turnaround, xuất Godot và Aseprite JSON, luồng `next`, installer cho hai agent, test |
| **Loại bỏ** | Card dựng sẵn, ảnh trình diễn, viewer, `--lock-head`, `--stabilize`, phụ thuộc `uv`, tên game thương mại trong prompt, release notes trong `SKILL.md` |

## Giấy phép

- Code và tài liệu gốc: MIT. `mannequins/` và `samples/`: CC0.
- `starters/` **không** được nêu trong file LICENSE; chỉ README và `STARTER_CATALOG.json` nói là CC0. Vì vậy skill mới chỉ lấy 8 style mẫu có trong `samples/`.
- Không lấy các nhân vật 青云 (`samples/xianxia_showcase/` và `cn_xianxia` ở `studio_64`, `heroic_128`), vì tên trùng với game 青云仙镇 mà repo gốc lấy làm chuẩn so sánh. `chibi_wuxia` và `cozy_wuxia` là nhân vật khác.

Chi tiết ghi công nằm trong [THIRD_PARTY_NOTICES.md](../skills/pixel-character-sprites/THIRD_PARTY_NOTICES.md).
