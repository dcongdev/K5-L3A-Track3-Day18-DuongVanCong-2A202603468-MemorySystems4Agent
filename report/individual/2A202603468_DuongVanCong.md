# Báo cáo cá nhân — Day18 Track3

## Thông tin và cách tái hiện

| Mục | Giá trị |
| --- | --- |
| Họ và tên | Dương Văn Công |
| MSSV | 2A202603468 |
| Môi trường | Windows, Python 3.15.2, chế độ offline |
| Cấu hình compact | Ngưỡng 600 token ước lượng, giữ 4 tin nhắn gần nhất |
| Phiên bản tái hiện | Mã nguồn, test và log đi kèm báo cáo tại cùng phiên bản repo |

Chạy các lệnh sau từ thư mục gốc trong môi trường Python đã kích hoạt.

```powershell
python -m pip install -r lab/config/requirements.txt
python lab/tools/check_frozen.py
python lab/tools/test_lab.py lab/tests/autograder -q
python lab/tools/test_lab.py lab/tests/student -q
python lab/tools/test_lab.py -q
python lab/src/benchmark.py
```

## Thiết kế memory

- **Short-term memory.** Baseline giữ toàn bộ tin nhắn của từng cặp user–thread trong RAM. Khi truy xuất, agent đọc các lượt người dùng theo thứ tự và cho fact mới hơn ghi đè fact cũ cùng trường. Thread mới bắt đầu với lịch sử trống. [BaselineAgent](../../lab/src/agent_baseline.py)
- **Persistent profile.** Advanced lưu các trường ổn định dưới dạng Markdown UTF-8 trong `User.md`, riêng cho từng user. Đường dẫn dùng ID mã hóa hex và được kiểm tra sau khi resolve. Khi phát hiện fact mới, agent cập nhật trường tương ứng. Khi tái tạo instance với cùng `state_dir`, agent đọc lại hồ sơ từ đĩa. Hồ sơ hiện tại được ưu tiên hơn fact trong summary và lịch sử gần để tránh trả lời theo thông tin đã cũ. [AdvancedAgent](../../lab/src/agent_advanced.py)
- **Compact memory.** Khi context vượt ngưỡng và còn tin nhắn cũ có thể nén, manager giữ nguyên phần recent theo cấu hình, hợp nhất fact theo trường và giữ tối đa sáu đoạn trích ngắn cho nội dung còn lại. Summary và bộ đếm được duy trì riêng theo thread. Một tin nhắn rất dài hoặc phần recent quá lớn vẫn có thể làm context vượt ngưỡng. [CompactMemoryManager](../../lab/src/memory_store.py)

Estimator dùng chung cho hai agent, tính `ceil(len(text.strip()) / 4)`. Trích xuất fact dùng quy tắc tiếng Việt cho các lời khẳng định và đính chính. Ví dụ, khi người dùng sửa nơi ở từ Hội An thành Vĩnh Long, trường nơi ở giữ giá trị Vĩnh Long. Câu hỏi về nơi ở, địa điểm đi họp và nghề được nhắc như câu đùa không được dùng để cập nhật thông tin ổn định.

## Kết quả benchmark

### Standard
| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | --- | --- | --- | --- | --- | --- |
| Baseline | 2541 | 11718 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2770 | 19146 | 1.000 | 5.000 | 349 | 0 |

### Long-Context Stress
| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | --- | --- | --- | --- | --- | --- |
| Baseline | 2568 | 21409 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2647 | 10395 | 1.000 | 5.000 | 297 | 10 |

Standard gồm 101 lượt huấn luyện và 14 câu recall trên 10 hội thoại. Long-Context Stress gồm 16 lượt huấn luyện và 3 câu recall trên một hội thoại. Hai agent nhận dữ liệu cùng thứ tự. Sau mỗi hội thoại, benchmark hỏi recall ngay và cấp một thread riêng cho từng câu hỏi. Thư mục state được tạo mới cho từng cặp agent–suite và tự dọn sau khi đo. Hai lần chạy cho output giống hệt nhau. [Mã benchmark](../../lab/src/benchmark.py) · [Log benchmark](../../lab/results/benchmark.txt)

**Cách tính các chỉ số.** Agent tokens only cộng token ước lượng của tin nhắn người dùng và câu trả lời, gồm cả các lượt recall. Prompt tokens processed cộng context được dùng ở từng lượt, gồm lịch sử đầy đủ với Baseline hoặc hồ sơ, summary và lịch sử gần với Advanced. Tin nhắn hiện tại được tính một lần trong mỗi lượt. Memory growth là chênh lệch tổng byte hồ sơ trước và sau suite. Compactions là tổng số lần thực sự nén lịch sử ở toàn bộ thread của suite.

Recall chuẩn hóa Unicode NFC và dùng `casefold()` trước khi so khớp. Mỗi câu được 1 nếu khớp đủ, 0,5 nếu khớp một phần và 0 nếu không khớp hoặc danh sách kỳ vọng rỗng. Điểm quality của từng câu bằng `5 × số chuỗi kỳ vọng khớp / tổng số chuỗi kỳ vọng`, hoặc 0 khi danh sách rỗng. Hai cột điểm là trung bình trên các câu recall của suite.

## Phân tích kết quả

- **Standard.** Advanced đạt recall 1,000 và không phát sinh compact. Prompt tăng từ 11.718 lên 19.146 token ước lượng, tương đương 63,39%, do mỗi lượt có thể mang thêm hồ sơ và các câu recall có nội dung. Hồ sơ tăng 349 byte trong suite.
- **Long-Context Stress.** Advanced vẫn đạt recall 1,000 và thực hiện 10 lần compact. Prompt giảm từ 21.409 xuống 10.395 token ước lượng, tương đương 51,45%. Trong cùng phép so, token hội thoại của Advanced cao hơn Baseline vì các câu recall trả về fact. Hai chỉ số phản ánh hai chi phí khác nhau.
- **Giới hạn.** Profile có thể giữ fact sai khi mẫu khẳng định hoặc phủ định được nhận diện sai. Summary có thể mất chi tiết ngoài các trường đã trích hoặc ngoài phần đoạn trích giữ lại. So khớp chuỗi có thể cho điểm dù câu trả lời chứa cả fact mới lẫn fact cũ, nên cần test correction riêng. Điểm 5,000 phản ánh mức khớp kỳ vọng trên bộ dữ liệu cố định. Token dựa trên ký tự, còn độ trễ, chi phí API và chất lượng ngữ nghĩa của mô hình nằm ngoài phép đo này.

## Kiểm thử

| Test cá nhân | Hành vi kiểm tra |
| --- | --- |
| `test_user_markdown_read_write_edit` | Tạo và đọc lại hồ sơ, sửa đúng một lần, giữ độc lập hai ID khác hoa/thường, đo byte UTF-8. |
| `test_compact_trigger` | Nén nhiều lần, giữ fact ban đầu, giữ đúng nội dung và thứ tự recent, tách counter giữa các thread. |
| `test_cross_session_recall` | Kiểm tra Baseline nhớ trong thread, Advanced nhớ sau khi tái tạo instance, ưu tiên nơi ở mới, tách user dùng chung thread ID và không ghi câu hỏi recall thành fact. |
| `test_compact_reduces_prompt_load_on_long_thread` | So sánh trên cùng chuỗi hội thoại dài. Advanced giảm prompt và hai agent có cùng số token hội thoại trong ca này. |

Khi đối chiếu kết quả recall, một yêu cầu nhắc lại có cụm “nuôi con gì” từng ghi đè trường thú cưng. Bộ trích xuất được sửa để bỏ qua yêu cầu recall và dấu hiệu nghi vấn. Test cá nhân xác nhận giá trị thú cưng vẫn được đọc đúng sau khi tạo lại instance lần nữa. [Test cá nhân](../../lab/tests/student/test_agents.py)

FROZEN khớp 39/39 file. Autograder đạt 27/27, test cá nhân đạt 4/4 và toàn bộ suite đạt 51/51. [Log autograder](../../lab/results/pytest-core.txt) · [Log test cá nhân](../../lab/results/pytest-student.txt)

## Tự đánh giá

| Tiêu chí | Điểm tự đánh giá | Bằng chứng |
| --- | ---: | --- |
| C1 | 5/5 | Estimator dùng chung và kết quả test CP1 |
| C2 | 10/10 | CRUD, số byte UTF-8, cách ly ID và đường dẫn |
| C3 | 15/15 | Giữ recent và fact qua nhiều lần nén, giảm prompt ở luồng dài |
| C4 | 10/10 | Baseline nhớ trong thread và cập nhật counter đầy đủ |
| C5 | 15/15 | Recall từ hồ sơ sau khi tạo lại instance |
| C6 | 10/10 | Kiểm thử correction, nhiễu và cách ly user |
| C7 | 10/10 | Hai bảng đủ sáu chỉ số, có công thức và phạm vi tính |
| C8 | 10/10 | Kiểm thử thứ tự recall, thread mới và hai lần benchmark lặp lại |
| C9 | 5/5 | Bốn test cá nhân có assertion hành vi |
| C10 | 10/10 | Báo cáo, hướng dẫn tái hiện và ba log thực thi |

**Điểm bắt buộc tự đánh giá: 100/100. Bonus: 0/10.** Phạm vi thực hiện của bài là chế độ offline bắt buộc.

## Tài liệu tham khảo

- [Hợp đồng và phép đo](../../docs/contracts.md)
- [Hướng dẫn thực hành](../../docs/student_guide.md)
- [Tiện ích chuẩn hóa và tách câu tiếng Việt](../../lab/src/vi_text.py)
