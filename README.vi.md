# pixel-character-sprites

[English](README.md) · **Tiếng Việt**

Skill cho **Claude Code** và **Codex**: biến mô tả hoặc ảnh tham khảo thành sprite sheet pixel art có animation, dùng được trong game.

Một image model vẽ nhân vật đè lên các pose card. Skill lo phần còn lại: tạo card và prompt, đổi ảnh thành pixel thật, kiểm tra từng frame, ghép sheet và xuất PNG, Aseprite JSON, Godot `.tres`.

- **Góc nhìn:** top-down 4 hướng, isometric 8 hướng, side-view
- **Nhân vật:** 5 cỡ người, ô từ 32 đến 128 px (nhân vật cao khoảng 24 đến 88 px), và thú bốn chân
- **Động tác:** idle, walk, run, jump, chém, phép, đỡ, trúng đòn, chết, 6 động tác giao tiếp, turnaround

> Skill không tự vẽ được. Codex có sẵn công cụ sinh ảnh (gói Free không có). Claude Code không có, nên agent sẽ đưa bạn prompt và ảnh cần đính kèm để tạo ở ứng dụng khác.

## Cài đặt

Cần Python 3.9 trở lên.

```bash
git clone https://github.com/nguyenbinhanltv/pixel-character-craft.git && cd pixel-character-craft
```

Lệnh dưới cài cho cả hai agent và tạo môi trường Python riêng có NumPy, Pillow:

```bash
scripts/install.sh --deps
```

| Muốn | Lệnh |
|---|---|
| Chỉ Claude Code (`~/.claude/skills/`) | `scripts/install.sh --agent claude` |
| Chỉ Codex (`~/.agents/skills/`) | `scripts/install.sh --agent codex` |
| Codex tại `~/.codex/skills/` | `scripts/install.sh --agent codex --codex-home` |
| Cài vào một dự án (`.claude/skills/` và `.agents/skills/`) | `scripts/install.sh --project ĐƯỜNG_DẪN` |
| Xem trước, không đổi gì | `scripts/install.sh --dry-run` |
| Gỡ khỏi tài khoản | `scripts/install.sh --uninstall` |
| Gỡ khỏi dự án | `scripts/install.sh --project ĐƯỜNG_DẪN --uninstall` |

Cài cho tài khoản dùng symlink, nên `git pull` là đủ để cập nhật. Cài vào dự án thì chép file; chạy lại lệnh để cập nhật. Script không ghi đè thứ nó không cài.

Chỉ cài một nơi: cho tài khoản **hoặc** cho dự án. Nếu có cả hai, Claude Code dùng bản của tài khoản, còn Codex hiện skill hai lần.

Codex vẫn đọc `~/.codex/skills/` nhưng tài liệu hiện chỉ nêu `~/.agents/skills/`. Cũng chỉ dùng một trong hai.

## Dùng nhanh

Mở phiên mới trong thư mục game rồi gọi skill:

| Agent | Gõ |
|---|---|
| Claude Code | `/pixel-character-sprites tạo hiệp sĩ áo choàng xanh, top-down, có đi bộ và chém kiếm` |
| Codex | `$pixel-character-sprites tạo hiệp sĩ áo choàng xanh, top-down, có đi bộ và chém kiếm` |

Agent hỏi phần còn thiếu, báo số ảnh cần tạo, rồi dừng hai lần để bạn duyệt: thiết kế nhân vật và animation đầu tiên. Kết quả nằm trong `out/` của thư mục job.

### Chạy tay

```bash
python3 skills/pixel-character-sprites/scripts/pixelchar.py setup sprites/knight --character "young knight, blue cape" --view topdown4 --profile studio_80 --cycles idle,walk
```

```bash
python3 skills/pixel-character-sprites/scripts/pixelchar.py next sprites/knight
```

`next` luôn cho biết việc tiếp theo. Xem thêm lệnh bằng `--help`, xem các lựa chọn bằng `list`.

## Kiểm tra

```bash
tests/run.sh ~/.local/share/pixel-character-sprites/venv/bin/python
```

```bash
~/.local/share/pixel-character-sprites/venv/bin/python tests/dry_run.py
```

Lệnh thứ hai chạy trọn ba job mẫu (turnaround và idle, combat, thiếu tham số) với image model giả lập. Nó chứng minh pipeline chạy đúng, không chứng minh chất lượng ảnh của model thật.

## Lỗi thường gặp

- **Không thấy skill:** mở phiên mới. Trong Codex, thử `/skills`.
- **Codex hỏi quyền liên tục:** thư mục chưa phải git repo nên Codex chạy ở chế độ chỉ đọc. Chạy `git init`.
- **Thiếu NumPy hoặc Pillow:** chạy lại `scripts/install.sh --deps` trong terminal của bạn.

## Tài liệu

- [Phân tích repo gốc](docs/rea-nb3-pixel-character-craft.vi.md)
- [Kế hoạch rebuild và mapping](docs/rebuild-plan.vi.md)
- [Skill](skills/pixel-character-sprites/SKILL.md)

## Giấy phép

Phát hành theo [giấy phép Apache 2.0](LICENSE) bởi [nguyenbinhanltv](https://github.com/nguyenbinhanltv). Bạn được dùng, sửa, chia sẻ và bán, kể cả trong dự án thương mại, miễn là giữ lại nội dung giấy phép và file [NOTICE](NOTICE), và ghi rõ file nào bạn đã sửa. Không kèm bảo hành nào.

| Phần | Giấy phép | Bản quyền |
|---|---|---|
| Code, dữ liệu và tài liệu của repo này | Apache 2.0 | 2026 nguyenbinhanltv và người đóng góp |
| Rig, dữ liệu dáng đi và một phần prompt, phát triển từ [nb3-pixel-character-craft](https://github.com/cayden970207/nb3-pixel-character-craft) | MIT | 2026 nb3-pixel-character-craft contributors |
| Nhân vật mẫu trong `assets/starters/` và ảnh dùng để test, lấy từ cùng dự án | CC0 1.0 | Không (phạm vi công cộng) |

Giấy phép áp dụng cho repo này, không áp dụng cho ảnh bạn tạo bằng nó. Với ảnh đó, hãy xem điều khoản của image model bạn dùng. Nguồn gốc từng phần nằm trong [ghi công bên thứ ba](skills/pixel-character-sprites/THIRD_PARTY_NOTICES.md).
