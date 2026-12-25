# Workroom Agent — hướng dẫn chi tiết

Phần giới thiệu ngắn, cách cài đặt và lần chạy đầu tiên nằm trong [README](../README.md). Tài liệu này hướng dẫn từng phần của ứng dụng.

Ứng dụng máy tính chạy cục bộ bằng Python cho bộ máy `agent_sim` hiện có. Có chủ đề sáng và tối, thanh bên cho không gian làm việc và cuộc trò chuyện, cùng vùng làm việc có nhiều thẻ. Bạn dùng bộ máy, mô hình và API của mình.

Giao diện dùng trực tiếp dự án dòng lệnh. Ứng dụng không sao chép logic của tác nhân hay sửa `config.ini`, `mcp_servers.json`, `.runtime_project` hoặc mã nguồn của dự án.

![Màn hình chính của Workroom Agent](screenshots/home.png)

## Khởi chạy

Bạn có thể khởi chạy bản phát hành như bất kỳ ứng dụng nào khác. Trên Windows, mở từ menu Start hoặc chạy `Workroom Agent.exe`. Trên macOS, mở từ thư mục Ứng dụng. Trên Linux, chạy tệp AppImage hoặc `./workroom-agent`. Xem [README](../README.md#download) để biết cần tải tệp nào cho từng hệ điều hành.

Nếu đã nhân bản kho mã nguồn, hãy chạy **`setup.bat`** một lần (`./setup.sh` trên macOS và Linux), rồi chạy **`start.bat`** (`./start.sh`). Bộ máy nằm trong thư mục `agent_sim` của kho mã nguồn này, nên bạn không cần tải thêm gì. Trên Windows, ứng dụng mở một cửa sổ, không có bảng điều khiển, qua `pythonw.exe`. Cửa sổ `start.bat` hiện thoáng qua rồi đóng. Mục **Cài đặt → Giới thiệu → Tạo lối tắt** tạo lối tắt trên màn hình nền và trong menu Start. Các lối tắt này mở thẳng cửa sổ ứng dụng. Khi ứng dụng chạy không có bảng điều khiển, mọi đầu ra được ghi vào `agent-sim.log` trong thư mục dữ liệu. Nếu không khởi động được, lý do xuất hiện trong hộp thoại và trong `agent-sim-start-error.log` cạnh `main.py`. Để xem đầu ra ngay khi có, hãy khởi chạy ứng dụng bằng **`start-console.bat`**.

Bạn cũng có thể chạy ứng dụng từ PowerShell trong thư mục kho mã nguồn.

```powershell
.\.venv\Scripts\python.exe main.py
```

Bạn có thể chỉ định bộ máy hoặc dự án khác khi khởi chạy.

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

`--data-dir "D:\agent-sim-data"` cho phép chọn một thư mục dữ liệu riêng, chẳng hạn cho một hồ sơ thử nghiệm độc lập.

## Phiên đầu tiên

1. Trong **Cài đặt → Kết nối**, kiểm tra địa chỉ máy chủ và chọn mô hình: nhấp vào ô sẽ hỏi máy chủ danh sách mô hình. “Kiểm tra kết nối” thử những gì đã nhập ở đó mà không lưu. Lần chạy đầu tiên, giao diện đọc các giá trị này từ `agent_sim/config.ini` và `AGENT_SIM_*`.
2. Tạo không gian làm việc bằng nút thư mục trên thanh bên, hoặc chọn thư mục dưới ô nhập.
3. Chọn mô hình và chế độ quyền, mô tả nhiệm vụ rồi nhấn Enter.
4. Yêu cầu phê duyệt công cụ và câu hỏi của tác nhân xuất hiện ngay trên ô nhập.
5. Nút bên phải mở bảng thay đổi phiên và Git, tệp, thống kê, tác nhân phụ và trình duyệt MCP tích hợp.

## Không gian làm việc

Một không gian có tên, một hoặc nhiều thư mục và các cuộc trò chuyện riêng. Thanh bên hiển thị chúng theo dạng cây. Mũi tên thu gọn không gian, `+` mở cuộc trò chuyện mới bên trong, nhấp chuột phải hoặc `⋯` mở các tùy chọn sửa và xóa.

Thư mục đầu tiên là thư mục chính, nơi cuộc trò chuyện mới bắt đầu. Chọn thư mục khác dưới ô nhập. Tác nhân truy cập được mọi thư mục của không gian. Chúng được thêm vào thư mục làm việc của bộ máy và liệt kê trong ngữ cảnh. Khi xóa không gian, các cuộc trò chuyện và thư mục vẫn còn trên đĩa. Cuộc trò chuyện không thuộc không gian nào nằm trong “Phiên gần đây”. Dùng menu của cuộc trò chuyện để di chuyển.

Trong dự án git, các cuộc trò chuyện mới có thể làm việc trên nhánh riêng (**Cài đặt → Tác nhân → Nơi cuộc trò chuyện mới làm việc trong dự án git**). Bạn có thể chọn một nhánh riêng cho mỗi cuộc trò chuyện hoặc một nhánh chung cho các cuộc trò chuyện trong cùng không gian làm việc. Nhánh nằm trong một thư mục riêng (một git worktree trong thư mục dữ liệu của ứng dụng), nên các cuộc trò chuyện chạy song song không lẫn công việc với nhau và bản sao làm việc của dự án giữ nguyên như lúc bạn để lại. Thư mục này không có các tệp bị git bỏ qua, chẳng hạn các phụ thuộc và `.env`. Tiêu đề cuộc trò chuyện hiển thị nhánh. Trong menu của cuộc trò chuyện, bạn có thể hợp nhất nhánh vào dự án hoặc xóa cả nhánh và thư mục của nó. Nếu xảy ra xung đột khi hợp nhất, dự án vẫn giữ nguyên trạng thái trước đó. Sơ đồ và webhook có cùng công tắc này cho từng lần chạy.

## Nhập phiên từ bảng điều khiển

**Nhập phiên** mở danh sách phiên dòng lệnh có tìm kiếm. Bạn không cần tự tìm tệp. **Chọn tệp…** nhận `conversation.json`, `history.jsonl`, bản kết xuất `/dump` và bản xuất từ Desktop.

Trình nhập đọc nhật ký từng bước `history.jsonl` vì `conversation.json` chỉ chứa bộ nhớ đã nén, mỗi lượt có một tin nhắn người dùng và một câu trả lời gộp. Ứng dụng khôi phục suy luận, văn bản giữa các bước, lệnh gọi công cụ cùng đầy đủ tham số và kết quả, lỗi, token và thời gian làm việc. Các khối được nhóm như trong cuộc trò chuyện mới. Với `/dump`, ứng dụng tự tìm nhật ký trong tệp lưu trữ của bộ máy.

Các lượt khôi phục từ phiên cũ lấy từ ảnh chụp và nhật ký `working_memory`. CLI cắt kết quả tại đó còn 8 000 ký tự và gộp suy luận của lượt. Các dấu nội bộ như `[RESTORED HISTORICAL SESSIONS…]` được ẩn trong tin nhắn người dùng, nhưng mô hình vẫn nhận chúng.

Bạn có thể tiếp tục cuộc trò chuyện sau khi nhập. Để cập nhật phiên đã nhập bằng phiên bản ứng dụng cũ, hãy nhập lại.

## Làm việc trong cuộc trò chuyện

- **Sửa và xóa.** Di chuột lên tin nhắn để hiện nút. Menu chuột phải có cùng thao tác. Sau khi sửa, ngữ cảnh lượt sau được dựng lại từ lịch sử nhìn thấy.
- **Gửi lại.** Trong cửa sổ sửa tin nhắn của bạn, nút này xóa mọi thứ sau tin nhắn đó và chạy lại lượt.
- **Tiếp tục tạo.** Nút xuất hiện ở câu trả lời bị ngắt, chẳng hạn khi mất kết nối. Câu trả lời tiếp tục trong cùng tin nhắn và giữ phần đã nhận.
- **Mã.** Khối mã có nút sao chép. Có thể xem phần hiển thị của các khối `svg` và `html`.
- **Hình ảnh.** Dán bằng Ctrl+V hoặc kéo ảnh vào cửa sổ. Hỗ trợ tối đa sáu tệp PNG, JPEG, GIF hoặc WebP. Ảnh lớn được thu nhỏ xuống 2048 px. Ảnh lưu vào thư mục phiên, tác nhân xem bằng `view_image`, và hình thu nhỏ hiện trong cuộc trò chuyện. Nếu “Thị giác” đang tắt, tính năng sẽ tự bật.
- **Kéo thả tệp.** Kéo tệp vào cửa sổ hoặc dán bằng Ctrl+V, tối đa tám tệp, mỗi tệp 20 MB. Có thể dùng tệp từ bất kỳ thư mục nào, kể cả khi cuộc trò chuyện dùng thư mục tạm. Trang giao diện đọc tệp, ứng dụng sao chép vào thư mục của cuộc trò chuyện này (`runtime/<id>/core/attachments`), còn tệp gốc vẫn giữ nguyên tại chỗ. Tệp văn bản tối đa 200 000 ký tự được đưa toàn bộ vào tin nhắn. Tệp lớn hơn hoặc tệp nhị phân được gửi dưới dạng đường dẫn tới bản sao để tác nhân mở bằng công cụ. Nút “+” đính kèm tệp dự án và chụp màn hình.
- **Tạo cuộc trò chuyện mới từ đây.** Dùng nút tạo nhánh cạnh tin nhắn hoặc mục trong menu chuột phải. Tách từ câu trả lời sẽ lấy toàn bộ lịch sử đến hết câu trả lời ấy. Tách từ tin nhắn của bạn sẽ lấy lịch sử trước đó và đưa tin nhắn vào ô nhập để chỉnh sửa rồi gửi. Tách từ câu trả lời cuối dùng nguyên bộ nhớ của bộ máy, còn tách ở giữa sẽ dựng lại bộ nhớ từ lịch sử nhìn thấy. Kết quả công cụ đầy đủ được sao chép. Cuộc trò chuyện cũ được giữ lại, cuộc mới có tên “… · nhánh”.
- **Thời gian tin nhắn.** Tin nhắn của bạn hiện giờ gửi. Câu trả lời hiện giờ bắt đầu và thời lượng (“14:32 · 2 phút 13 giây”). Tin nhắn ngày khác hiện cả ngày. Thời gian có trong bản xuất Markdown/HTML và kết quả tìm kiếm. Ẩn trong **Cài đặt → Giao diện**. Tin nhắn trước phiên bản này không có giờ.
- **Tên cuộc trò chuyện** (**Cài đặt → Tác nhân**, “Mô hình đặt tên cuộc trò chuyện”, bật). Mô hình viết một tên ngắn ở đầu câu trả lời đầu tiên, và ứng dụng lấy dòng đó ra trước khi bạn thấy. Việc này không cần yêu cầu riêng và giữ nguyên bộ nhớ đệm của máy chủ. Nếu chưa có chủ đề, chẳng hạn sau một lời chào, ứng dụng hỏi lại cùng các tin nhắn tiếp theo của bạn, tổng cộng ba lần. Khi bạn sửa hoặc gửi lại tin nhắn đầu tiên, cuộc trò chuyện được đặt tên mới. Tên do chính bạn đặt không bao giờ bị thay.
- **Câu trả lời mới trong cuộc trò chuyện khác.** Khi một lượt hoàn tất ở cuộc trò chuyện không mở, danh sách hiện chấm bên cạnh. Chấm biến mất khi bạn mở cuộc đó. Tắt trong **Cài đặt → Giao diện**.
- **Token bên cạnh câu trả lời.** Bên cạnh giờ là số token đọc ở yêu cầu cuối cùng và số token viết trong lượt, ví dụ “45,2K → 830 token”, theo số máy chủ đếm. “≈” đánh dấu ước tính nếu máy chủ không gửi số liệu. Bản xuất cũng có các số này. Có thể tắt ở cùng chỗ.
- **Bộ đệm bên cạnh câu trả lời** (**Cài đặt → Giao diện → Bộ đệm máy chủ**, bật). “Bộ đệm 41K · đọc lại 3,4K” cho biết bao nhiêu token lấy từ bộ đệm trong yêu cầu đầu tiên và bao nhiêu được đọc lại trong cả lượt. Chú giải chia theo yêu cầu. Nếu máy chủ làm mất phần đã giữ từ yêu cầu trước vượt ngưỡng (mặc định 8 000 token), biểu tượng nổi bật và nêu nguyên nhân có thể: đổi mô hình, bộ công cụ, lời nhắc hệ thống hoặc slot, nén hay sửa lịch sử, cuộc trò chuyện khác hoặc tác nhân phụ chiếm bộ đệm, hoặc khởi động lại. Nội dung mới như tin nhắn và kết quả công cụ không tính là mất bộ đệm. Số liệu lấy từ máy chủ (`timings.cache_n`/`prompt_n` của llama.cpp, `prompt_tokens_details.cached_tokens` của máy chủ tương thích OpenAI). Nếu máy chủ không gửi, biểu tượng không xuất hiện.
- **Tránh đọc lại lời nhắc không cần thiết** (**Cài đặt → Tác nhân → Bộ đệm máy chủ**). Máy chủ có bộ đệm (llama.cpp với một slot) dùng lại hội thoại nếu phần đầu yêu cầu không đổi. Bốn công tắc giữ phần đầu ổn định, mỗi công tắc cũng có thể khôi phục cách làm trước:
  - **Lập kế hoạch cùng lời nhắc và công cụ** (bật). Yêu cầu lập kế hoạch dùng cùng lời nhắc hệ thống, công cụ và lịch sử như yêu cầu làm việc. Chỉ dẫn lập kế hoạch nằm cuối, sau tin nhắn. Trước đây máy chủ phải đọc toàn bộ cuộc trò chuyện hai lần mỗi lượt vì bước lập kế hoạch có lời nhắc và công cụ riêng. Nay chỉ phải đọc phần cuối. Quy tắc bộ máy chặn ghi khi lập kế hoạch trước khi chạy hook hay hiện thẻ phê duyệt. “Đọc khi lập kế hoạch” cho phép đọc tệp. Các thao tác khác vẫn bị chặn.
  - **Danh sách công cụ cố định** (bật, áp dụng khi “Lược đồ công cụ đầy đủ” tắt). Tác nhân gọi công cụ tìm được qua `tool_search` bằng `use_tool(name, arguments)`. Danh sách trong yêu cầu và tên công cụ tải sau trong lời nhắc hệ thống giữ nguyên. Cuộc trò chuyện hiển thị lệnh gọi công cụ gốc, còn quyền và hook áp dụng theo tên công cụ.
  - **Chế độ quyền trong lời nhắc hệ thống** (tắt). Khi đổi chế độ “Chỉ xem” hoặc danh sách công cụ cần phê duyệt, tác nhân nhận thông tin cùng tin nhắn của bạn (`<permission_state>`). Thông báo tắt lập kế hoạch cho lượt này cũng đi cùng tin nhắn. Trước đây các mục này nằm trong lời nhắc hệ thống, nên chuyển chế độ hay nút “Lập kế hoạch trước” làm máy chủ đọc lại toàn bộ.
  - **Tiêu đề ghi chú trong lời nhắc hệ thống** (tắt). Xem “Bộ nhớ”.
- **Bộ đệm cuộc trò chuyện trên đĩa máy chủ** (**Cài đặt → Kết nối**, tắt). Chỉ dùng với llama.cpp chạy cùng `--slot-save-path FOLDER`. Trước khi tác nhân phụ hoặc cuộc trò chuyện khác dùng slot, bộ đệm hiện tại được lưu vào đĩa máy chủ (`POST /slots/<id>?action=save`, một tệp `agentsim-<chat>.bin` mỗi cuộc). Trước yêu cầu tiếp theo của cuộc trò chuyện, bộ đệm được nạp lại (`action=restore`) để tránh đọc lại. Không lưu bộ đệm tác nhân phụ. Chỉ lưu từ 8 000 token, có thể đổi ngưỡng. Với cuộc trò chuyện ngắn, đọc lại nhanh hơn. Ứng dụng lưu slot của mọi cuộc trò chuyện trong `slot-cache.json` ở thư mục dữ liệu. Tất cả diễn ra trong hàng đợi yêu cầu mô hình chung. Ứng dụng biết slot nếu bật “Slot llama.cpp” hoặc máy chủ chỉ có một slot. Nếu không hỗ trợ, ứng dụng thông báo và không tiếp tục hỏi máy chủ. Tệp ở trên máy chủ, có thể từ hàng trăm MB đến vài GB cho cuộc trò chuyện dài. Xóa cuộc trò chuyện không xóa tệp. Dòng thời gian có thanh “Bộ đệm cuộc trò chuyện từ đĩa máy chủ”, còn chú giải biểu tượng hiển thị số token được nạp.
- **Mô hình của riêng bạn chỉ với một lần bấm** (bước “Mô hình” của phần thiết lập lần đầu và **Cài đặt → Máy chủ mô hình**). Ứng dụng xem card đồ họa, bộ nhớ và các ổ đĩa rồi đề xuất engine, mô hình và thư mục; “Tải xuống và khởi động” lo phần còn lại. Engine được chạy thử trước khi tải mô hình, nên một bản dựng không chạy được ở đây gây tốn kém rất ít và ứng dụng sẽ đề xuất bản khác. Quá trình tải xuống tiếp tục được sau khi bị ngắt, tạm dừng hoặc đóng ứng dụng, và mọi tệp đều được đối chiếu với SHA-256. Sau đó mô hình được khởi động, được yêu cầu đưa ra một câu trả lời và một lệnh gọi công cụ, rồi được chọn cho các cuộc trò chuyện mới. “Đổi” mở ra phần engine (llama.cpp, KoboldCpp, Ollama, một chương trình bạn có sẵn, hoặc tệp nén theo địa chỉ), phiên bản và bản dựng của nó, mô hình, các thư mục và các nguồn (mirror của Hugging Face, danh sách mô hình của riêng bạn, một khóa). Ngoài các mô hình được đề xuất, mọi mô hình GGUF trên Hugging Face đều có thể tìm ở đó theo tên hoặc địa chỉ: chỉ các tệp của bản dựng đã chọn được tải xuống, cùng với bảng n-gram nếu bản dựng không kèm sẵn. Nếu có lỗi, thẻ sẽ cho biết lý do và nên làm gì tiếp. Những gì đã tải xuống nằm ở phần dưới của cùng trang: cập nhật engine hoặc quay về phiên bản trước, xóa, hoặc di chuyển các thư mục. LM Studio và Strata được cài từ trang riêng của chúng.
- **Máy chủ mô hình do ứng dụng khởi động** (**Cài đặt → Máy chủ mô hình**). Một hồ sơ khởi động máy chủ trên máy tính này: ứng dụng chạy lệnh của nó, cho biết máy chủ có phản hồi không, lưu những gì nó in ra và dừng nó khi ứng dụng đóng, trừ khi hồ sơ yêu cầu để nó chạy tiếp; hồ sơ cũng có thể khởi động cùng ứng dụng. Với llama.cpp, Strata, Ollama, LM Studio, KoboldCpp và vLLM, bạn chọn một thiết lập sẵn (một cuộc trò chuyện với toàn bộ ngữ cảnh, nhiều cuộc trò chuyện và tác nhân phụ, ít bộ nhớ video, chỉ bộ xử lý), chương trình, mô hình và ngữ cảnh, rồi ứng dụng viết lệnh và hiển thị đúng như nó sẽ chạy; “Tự viết lệnh” giao lệnh cho bạn, dành cho engine khác hoặc phiên bản khác. Chương trình và mô hình được tìm trên máy này: ở nơi hồ sơ chỉ ra, trong PATH và nơi trình cài đặt đặt chúng; sau đó bạn chọn mô hình từ danh sách: mô hình của chính Strata theo họ và bản dựng, mô hình Ollama, tệp GGUF từ LM Studio, Hugging Face, bộ nhớ đệm của llama.cpp và các thư mục hồ sơ đã dùng, và mô hình Hugging Face cho vLLM. Phần lớn mô hình xem được ảnh để phần đó trong một tệp `mmproj` riêng: ứng dụng tìm nó bên cạnh mô hình và báo khi thiếu. “Dùng cho trò chuyện” đưa địa chỉ của hồ sơ vào **Cài đặt → Kết nối**. Hồ sơ ở lại trên máy tính này và không bao giờ nằm trong tệp cài đặt.
- **Trả lời lại.** Nút ở câu trả lời cuối tạo lại từ cùng yêu cầu. Câu cũ giữ dưới dạng biến thể (**Cài đặt → Giao diện**, “Giữ câu trả lời trước”, bật). Dùng ‹ 2/3 › để chuyển. Cuộc trò chuyện tiếp tục từ bản đang thấy và bộ nhớ bộ máy được dựng lại theo bản đó. Thay đổi tệp của các bản cũ không được hoàn tác.
- **Nội dung trực quan trong câu trả lời** (**Cài đặt → Tác nhân**, bật). Tác nhân có thể vẽ bản mẫu, sơ đồ, biểu đồ nhỏ hoặc đặt các lựa chọn cạnh nhau ngay trong câu trả lời, bằng màu của giao diện bạn đang dùng. Các nút trong nội dung trực quan chèn câu trả lời vào ô nhập sau phần bạn đã gõ. Bạn tự gửi câu trả lời. Nội dung trực quan chạy trong môi trường cách ly và không thể truy cập ứng dụng hay Internet. Nút có biểu tượng con mắt chuyển sang chế độ xem mã của nội dung đó. Mỗi yêu cầu có thêm khoảng 130 token cho tính năng này. Quy tắc vẽ chỉ được gửi khi tác nhân vẽ.
- **Nội dung đa phương tiện trong câu trả lời** (**Cài đặt → Giao diện**, bật). Khi tác nhân nêu một hình ảnh, GIF, video hoặc âm thanh trong câu trả lời (`![nội dung](đường dẫn)`), cuộc trò chuyện hiện tệp đó ngay tại chỗ. Đường dẫn là tuyệt đối hoặc tương đối so với dự án. Đưa con trỏ lên hình ảnh sẽ thấy kính lúp; nhấp để mở ở giữa cửa sổ, và nhấp tại đó, vào hình hoặc bên cạnh hình, hoặc Esc để đóng. Một nút phía trên hình lớn hơn cửa sổ hiển thị hình ở kích thước thật. Khi tắt “Phát GIF trong cuộc trò chuyện”, GIF đứng yên ở khung hình đầu tiên cho đến khi bạn mở. Trang hoàn toàn không tải tệp từ web: ứng dụng tải tệp, mặc định chỉ sau khi bạn nhấp, vì địa chỉ do mô hình viết có thể mang dữ liệu mà nó bị lừa làm lộ. “Nội dung đa phương tiện từ web” cho phép đổi thành luôn luôn hoặc không bao giờ. Tệp được nhận biết theo nội dung chứ không theo tên, nên chỉ nội dung đa phương tiện thật mới được hiện.
- **Danh sách nhiệm vụ của tác nhân.** Trên ô nhập, danh sách thu gọn được cho thấy nội dung cuối tác nhân ghi qua `todo_write`, vòng tiến độ, nhiệm vụ hiện tại và dấu hoàn tất. Hiện khi còn việc chưa xong. Có thể tắt cùng chỗ.
- **Dàn ý cuộc trò chuyện dài.** Dải bên phải xuất hiện từ sáu tin nhắn, cho thấy yêu cầu, lỗi, dấu trang, mục tiêu và khung vùng hiện trên màn hình. Nhấp để tới tin nhắn. Tắt cùng chỗ.
- **Hai cuộc trò chuyện cạnh nhau** (cùng chỗ, rộng 520 px). Nhấp chuột phải vào một cuộc trong danh sách và chọn “Mở bên cạnh”. Cuộc trò chuyện đang hoạt động ở bên phải có ô nhập và nút dừng riêng. “Đặt làm cuộc trò chuyện chính” đổi vị trí hai cuộc. Dùng menu chuột phải của thẻ tác nhân phụ để mở cạnh cuộc trò chuyện.
- **“Hỏi về nội dung này”.** Chọn một phần tin nhắn để hiện nút phía trên. Nút chèn phần đã chọn dưới dạng trích dẫn (`> …`). Tắt trong **Cài đặt → Giao diện → Trong cuộc trò chuyện**.
- **Đường dẫn tệp là liên kết.** Đường dẫn trong đoạn `mã` (`src/app.py`, `src/app.py:42`, `.env`) hoặc liên kết tương đối trong câu trả lời mở đúng dòng ở bảng bên. Nếu cuộc trò chuyện đã sửa tệp, thẻ “Thay đổi” hiển thị phần khác biệt. `console.log` và `process.env` không trở thành liên kết. Tắt cùng chỗ.
- **Phím tắt trò chuyện.** `Alt+↑` / `Alt+↓` đến tin nhắn trước hoặc sau. `Ctrl+Tab` / `Ctrl+Shift+Tab` chuyển thẻ phía trên. Sửa trong **Cài đặt → Phím tắt** hoặc tắt trong **Giao diện → Trong cuộc trò chuyện**.
- **Thứ tự thẻ phía trên cuộc trò chuyện.** Kéo thẻ trong nhóm của nó (sát mép, đã ghim hoặc còn lại). Ứng dụng nhớ thứ tự. Tắt ở cùng chỗ.
- **Nhập giọng nói** (**Cài đặt → Giọng nói**, tắt). Nhấn micrô cạnh ô nhập và nói. Thời gian ghi hiện trên nút. Nhấn lần nữa để chèn văn bản nhận dạng, hoặc `Esc` để hủy. Bản ghi (WAV, 16 kHz, mono) chỉ gửi tới máy chủ nhận dạng trong cài đặt: whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, địa chỉ `http://127.0.0.1:8178/inference`) hoặc máy chủ tương thích OpenAI (`…/v1/audio/transcriptions`, như faster-whisper-server, speaches, LocalAI). Không dùng nhận dạng của trình duyệt vì Edge gửi âm thanh lên đám mây Microsoft. Địa chỉ thường dùng được điền sẵn khi bạn chọn chương trình, và “Thử mic” kiểm tra mọi thứ trước khi bạn lưu. Có thể gửi ngay nội dung đã nhận dạng.
- **Đọc to câu trả lời** (**Cài đặt → Giọng nói**, tắt). Nút dưới câu trả lời sẽ đọc nó, nhấn lần nữa thì dừng; mã, liên kết và bảng được bỏ qua. Giọng hệ thống phát trên máy tính này mà không cần máy chủ, và giọng trực tuyến của trình duyệt không được dùng. Hoặc chỉ định một máy chủ giọng nói có địa chỉ kiểu OpenAI (`…/v1/audio/speech`, như Kokoro-FastAPI, openedai-speech hoặc LocalAI): văn bản chỉ đi đến đó, từng đoạn một. “Nghe thử giọng” cho bạn nghe trước. Mỗi câu trả lời mới có thể được đọc ngay.
- **Dấu trang.** Đánh dấu tin nhắn bằng nút cạnh tin nhắn hoặc menu chuột phải. Một vạch hiện phía trái tin nhắn. Nút dấu trang ở đầu cuộc trò chuyện mở dấu trang của cuộc đó, còn “Dấu trang và ghi chú” dưới thanh bên mở danh sách của dự án hoặc của mọi cuộc. Nhấp để mở đúng tin nhắn.
- **Ghi chú.** Chọn đoạn văn trong cuộc trò chuyện rồi nhấn “Vào ghi chú” cạnh đó hoặc trong menu chuột phải, hay tự viết trong cửa sổ “Dấu trang và ghi chú”. Ghi chú nằm trong dự án của nó cho đến khi bạn nhấn “Chỉ ở …” bên dưới: khi đó nó hiện ở mọi dự án. Tên cuộc trò chuyện dưới ghi chú dẫn về đúng tin nhắn; cuộc trò chuyện bị xóa thì ghi chú vẫn còn. Không mô hình nào thấy ghi chú của bạn: “Vào tin nhắn” đưa ghi chú vào ô tin nhắn dưới dạng trích dẫn, và chỉ như vậy nó mới đến mô hình.
- **Bảng lệnh** (`Ctrl+Shift+P`). Tìm bất kỳ thao tác nào (cuộc trò chuyện mới, tìm kiếm, lập kế hoạch, chế độ quyền, đổi mô hình, xuất, lưu trữ, nén ngữ cảnh, thùng rác, bộ nhớ…) hoặc cài đặt. Dùng mũi tên để chọn, Enter để chạy. Cài đặt được tô sáng trong thẻ của nó.
- **Phím tắt** (`F1`). Một trang liệt kê mọi tổ hợp. Đổi phím bảng lệnh và trang tra cứu trong **Cài đặt → Phím tắt**. Có thể dùng F1–F12 mà không cần Ctrl.
- **Mũi tên lên.** Trong ô nhập trống, gọi lại tin nhắn cũ từ mới đến cũ. ↓ đi ngược lại như trong terminal. Văn bản đã nhập không bị thay. Tắt trong **Cài đặt → Chung**.
- **Dừng suy luận.** Khi mô hình suy luận, nút xuất hiện dưới ô nhập. Thẻ của tác nhân phụ có nút riêng chỉ tác động đến tác nhân đó. Nút chính chỉ tác động đến tác nhân chính. Luồng câu trả lời dừng, lượt vẫn tiếp tục và phần suy luận đã có vẫn nằm trong cuộc trò chuyện. Chọn cách tiếp tục ở **Cài đặt → Tác nhân → Dừng suy luận**:
  - **Tự động** (mặc định). Dùng “Hoàn tất phần suy luận” khi suy luận có trong câu trả lời giữa các thẻ `<think>` (llama.cpp), nếu không dùng “Gửi tin cho mô hình”.
  - **Hoàn tất phần suy luận.** Gửi lại cùng câu trả lời với phần suy luận đã đóng và câu cuối từ góc nhìn mô hình (“Người dùng đã dừng suy luận của tôi…”). Mô hình tiếp tục câu trả lời hoặc gọi công cụ. Máy chủ đã lưu nội dung vào bộ đệm nên không đọc lại. Cần máy chủ có thể tiếp tục tin nhắn cuối của mô hình. llama.cpp làm được nếu không khởi chạy với `--no-prefill-assistant`.
  - **Gửi tin cho mô hình.** Thêm tin nhắn ở cuối với phần đã suy luận và yêu cầu hành động ngay. Thay đổi nội dung trong cài đặt. `{reasoning}` là chỗ điền suy luận. Phần trước đó giữ trong bộ đệm máy chủ.
  - **Tắt suy luận.** Gửi tin nhắn và tắt suy luận như cách cũ. Máy chủ đặt mức suy luận ở đầu lời nhắc (Strata, gpt-oss) vì thế đọc lại toàn bộ ngữ cảnh. Ba cách đầu giữ nguyên thiết lập của yêu cầu.
- **Phiên phụ.** Tác nhân có thể khởi chạy phiên riêng bằng `start_session` như nhờ đồng nghiệp. Nó tự viết nhiệm vụ chi tiết và mặc định dùng thư mục của cuộc trò chuyện hoặc một thư mục trong không gian. Việc khởi chạy cần phê duyệt như mọi thao tác. Phiên mới có biểu tượng ↳ trong danh sách. Nút “Mở phiên” mở phiên từ lệnh gọi. `session_status` cho tác nhân biết trạng thái và câu trả lời cuối.
- **Tác nhân phụ chạy nền** (**Cài đặt → Tác nhân phụ**, “Cho tác nhân phụ chạy nền”, bật). Khi tắt, `delegate_task` và `continue_subagent` không có tham số `background`. Tác nhân chính luôn đợi kết quả, kể cả nếu định nghĩa tác nhân phụ yêu cầu chạy nền. Với mô hình cục bộ một slot, hai luồng vẫn lần lượt chạy. Lệnh gọi mô hình khác (`call_model`) vẫn đến các máy chủ riêng.
- **Bảng điều khiển cuộc trò chuyện** (**Cài đặt → Bảng điều khiển**, bật). Nút trên thanh trên cùng (hoặc ``Ctrl+` ``) mở thẻ “Bảng điều khiển”. Shell đang chạy của cuộc trò chuyện (PowerShell trên Windows, còn lại pwsh hoặc bash) giữ thư mục, biến và môi trường đang kích hoạt giữa các lệnh. `Enter` chạy, `Shift+Enter` xuống dòng, `↑`/`↓` gọi lại lệnh, `Ctrl+C` dừng (shell khởi động lại trong cùng thư mục), `Ctrl+L` xóa màn hình. Khi một lệnh đang chạy, dòng đã nhập được gửi đến đầu vào của nó, chẳng hạn để trả lời câu hỏi của chương trình. Tác nhân:
  - thấy các lệnh bạn chạy sau tin nhắn trước và đầu ra của chúng cùng tin nhắn tiếp theo (`<terminal_activity>`, tối đa 6 000 ký tự, lệnh mới trước). Có thể tắt.
  - chạy lệnh bằng `terminal_run`. Mỗi lệnh đều cần phê duyệt như `run_command`. Lệnh được đánh dấu “tác nhân”, và thẻ hiện mà không giành tiêu điểm. Sau tối đa 600 giây, bảng điều khiển khởi động lại.
  - đọc toàn bộ bảng điều khiển bằng `terminal_read`.
  Bảng điều khiển có trong cuộc trò chuyện mới trước cả tin nhắn đầu. Nó mở tại thư mục đã chọn. Tin nhắn đầu gắn bảng điều khiển với cuộc trò chuyện vừa tạo và gửi cho tác nhân những gì bạn đã chạy. Có thể tắt riêng công cụ của tác nhân bằng “Tác nhân được dùng bảng điều khiển”. Dừng lượt cũng dừng lệnh của tác nhân trong bảng điều khiển. Xóa cuộc trò chuyện sẽ đóng bảng điều khiển.
- **Nhấp chuột phải.** Trong ô nhập, có thể cắt, sao chép, dán và chọn tất cả. Văn bản đã chọn có thể sao chép.
- **Tác nhân phụ.** Mỗi tác nhân có một thẻ cạnh **Mã**. Đóng bằng dấu × rồi mở lại từ hàng phía trên cuộc trò chuyện. Khi tác nhân phụ đang chạy một công cụ, tiêu đề thẻ hiện “Dừng công cụ hiện tại: tên”. Nút chỉ ngắt lệnh gọi đó. Bạn có thể viết lý do để tác nhân phụ nhận lý do trong kết quả và tiếp tục tác vụ mà không dùng lệnh gọi ấy. “Hủy” dừng cả tác nhân phụ. “Trả lời ngay” yêu cầu tác nhân phụ trả lời ngay: công cụ đang chạy bị dừng, các lệnh gọi công cụ tiếp theo bị từ chối, và nó viết báo cáo từ những gì đã có. Nhiệm vụ không bị hủy.
- **Nhắn cho tác nhân phụ khi nó đang làm việc** (**Cài đặt → Tác nhân phụ**, bật). Dưới nhật ký của mỗi tác nhân phụ có thêm một ô nhập: trong thẻ của nó, trong bảng Tác nhân phụ và bên cạnh cuộc trò chuyện. Điều bạn viết chờ bước hiện tại của tác nhân phụ đó kết thúc (một lệnh gọi công cụ xong hoặc mô hình viết xong) rồi được thêm vào cuối cuộc trò chuyện riêng của nó, giống như tin gửi cho tác nhân chính lúc nó đang làm việc; không có gì trước đó bị viết lại, nên máy chủ mô hình vẫn giữ bộ nhớ đệm. Suy luận không bị ngắt: muốn bước kết thúc sớm hơn, hãy dùng “Dừng suy luận” hoặc “Dừng công cụ” trong thẻ của tác nhân phụ. Tác nhân phụ đang viết báo cáo sẽ nhận tin của bạn kèm bản nháp đó và làm tiếp thay vì kết thúc. Khi tác nhân phụ chưa nhận tin, tin nằm dưới nhật ký cùng nút “Lấy lại”; tin mà nó không bao giờ đọc (nó đã xong, bị dừng, hoặc hết thời gian hay hết lần gọi mô hình) vẫn ở đó, được đánh dấu là chưa đến nơi. Tác nhân phụ đã xong không nhận tin nữa, và ô nhập nói rõ điều đó. Tin của bạn không tính vào số lần gọi mô hình của tác nhân phụ. Tác nhân chính thấy trong kết quả của tác nhân phụ rằng bạn đã nhắn cho nó. Dùng được với tác nhân phụ mà tác nhân đang chờ, tác nhân phụ chạy nền và mô hình khác được gọi như tác nhân phụ; mô hình không có công cụ nhận tin của bạn sau câu trả lời, trong cùng cuộc trò chuyện. Hãy tắt nếu mô hình xử lý kém khi nhận tin giữa lúc viết báo cáo: ô nhập sẽ biến mất.
- **Phiên.** Menu chuột phải cho phép đổi tên và mô tả, ghim, lưu trữ, xuất, chuyển vào không gian, xóa và “Dùng”.
- **Nhiều cuộc trò chuyện cùng lúc.** Ctrl và nhấp chọn một cuộc. Shift và nhấp chọn dải đến cuộc được chọn cuối. Khi đã chọn mục nào, nhấp bình thường cũng chọn. Thanh trên danh sách cho phép đưa vào hoặc lấy khỏi kho lưu trữ, ghim, chuyển không gian, chuyển vào Thùng rác (có xác nhận), chọn tất cả cuộc trò chuyện đang hiện hoặc bỏ chọn. Esc cũng bỏ chọn. Không thể đưa cuộc đang chạy vào Thùng rác. Ứng dụng có thông báo về việc này.
- **Thùng rác.** Phiên đã xóa đi vào Thùng rác cùng thư mục bộ máy và bản nháp. Mở bằng nút phía trên danh sách phiên. Khôi phục chỉ với một lần nhấp. Sau 30 ngày (**Cài đặt → Chung**), phiên bị xóa vĩnh viễn. Cơ sở dữ liệu được sao chép hằng ngày vào `backups` ở thư mục dữ liệu, giữ bảy bản. Với mỗi bản, cửa sổ cho biết cuộc trò chuyện nào không có trong danh sách hay Thùng rác và cho phép khôi phục. Bộ nhớ bộ máy của chúng được dựng lại từ tin nhắn.
- **Xuất.** Chọn Markdown để đọc hoặc gửi, một trang HTML tự chứa mở ngoại tuyến trong mọi trình duyệt (Markdown do bản tích hợp của marked và DOMPurify hiển thị), hoặc JSON để nhập lại. Tài liệu phân biệt tin nhắn người dùng, của tác nhân, tin nhắn trong khi tác nhân làm việc và tin nhắn tự động. Lệnh gọi có cả tham số và kết quả, kết quả dài bị cắt còn 20 000 ký tự. Tác nhân phụ có mục riêng.
- **Tìm trong mọi cuộc trò chuyện.** `Ctrl+K` tìm theo tên và nội dung: tin nhắn của bạn, câu trả lời của tác nhân, lệnh gọi có tham số và kết quả, các cuộc trao đổi của tác nhân phụ. Tất cả từ khóa phải có cùng một chỗ, không phân biệt hoa thường. Nhấp mở phiên và tô sáng tin tìm được.
- **Bộ lọc tìm kiếm.** Dưới ô tìm kiếm (`Ctrl+K`), “Dấu trang” chỉ giữ tin đã đánh dấu, “Lỗi công cụ” chỉ giữ lệnh gọi lỗi. Có thể lọc khoảng thời gian (hôm nay, 7 ngày, 30 ngày) và thư mục dự án. Bộ lọc dùng được không cần từ khóa, ví dụ tìm mọi lỗi công cụ tuần qua.
- **Giới hạn lượt** (**Cài đặt → Tác nhân**, tắt). Sau thời gian (30 phút) hoặc số lệnh gọi công cụ (100) của tác nhân chính, hệ thống hỏi trước lệnh gọi tiếp. Chọn “Tiếp tục”, “Dừng lượt” hoặc “Trả lời ngay, không dùng công cụ” trên thẻ hay nút Telegram. Có thông báo đi kèm. “Tiếp tục” cấp thêm cùng lượng thời gian hoặc số lệnh gọi. Văn bản tự nhập cũng tiếp tục lượt và được gửi cho tác nhân. Cùng chỗ này có thời gian chờ và cách xử lý khi không có phản hồi.
- **Phát hiện vòng lặp** (cùng chỗ, bật). Nếu cùng công cụ và tham số được gọi liên tiếp, lần thứ ba tác nhân nhận gợi ý đổi cách. Đến lần thứ năm, lượt tạm dừng và hỏi bạn. Nếu không có trả lời trong năm phút, tác nhân nhận thông báo có thể đang lặp. Nó dừng gọi công cụ và giải thích đã thử gì, vướng ở đâu. Với tác nhân phụ, lệnh gọi lặp bị chặn ngay. Bạn có thể đổi số lần và thời gian chờ.
- **Mục tiêu: `/goal condition`**. Tác nhân bắt đầu làm việc theo điều kiện ngay và tiếp tục theo lượt. Sau mỗi lượt, một bước kiểm tra xem đã đạt mục tiêu chưa. Nếu còn thiếu, tác nhân được báo phần thiếu và tự tiếp tục. Tin nhắn đó mang nhãn “Hướng tới mục tiêu”. Mục tiêu đạt được hoặc không thể đạt sẽ được xóa, lý do hiện trong cuộc trò chuyện và thông báo được gửi.
  - `/goal` hiển thị điều kiện, thời gian, lượt, lượt kiểm tra và kết quả gần nhất. `/goal clear` (hoặc `stop`, `off`, `reset`, `none`, `cancel`) xóa mục tiêu. `/goal` mới thay mục tiêu cũ. Mỗi cuộc trò chuyện một mục tiêu, giữ qua lần khởi động lại.
  - Bảng mục tiêu trên ô nhập hiện điều kiện, trạng thái và kết quả kiểm tra gần nhất. Nhấp để xem chi tiết, chọn × để xóa hoặc “Tiếp tục” để bỏ tạm dừng.
  - Mục tiêu tạm dừng đến khi bạn gửi tin mới nếu lượt bị dừng hoặc lỗi, tác nhân không gọi công cụ trong vài lượt liên tiếp (3), hết giới hạn lượt (30, 0 là không giới hạn) hoặc phép kiểm tra ba lần không nhận được câu trả lời. Khi còn lệnh chạy nền hoặc tác nhân phụ, phép kiểm tra đợi lượt mà sau đó không còn gì chạy.
  - **Mô hình kiểm tra** (**Cài đặt → Tác nhân → Mục tiêu**). Mặc định kiểm tra bằng mô hình của cuộc trò chuyện. Mô hình nhận lại yêu cầu cuối với cùng cài đặt và công cụ, kèm câu trả lời của nó và câu hỏi đã đạt mục tiêu chưa. JSON trả lời đạt, chưa đạt hoặc không thể đạt, cùng lý do. Máy chủ có cuộc trò chuyện trong bộ đệm chỉ đọc câu hỏi. Câu hỏi không vào bộ nhớ trò chuyện. Bạn cũng có thể chọn “Mô hình khác” để có góc nhìn mới. Mô hình đó nhận cuộc trò chuyện dưới dạng văn bản.
  - Phép kiểm tra chỉ thấy cuộc trò chuyện, không chạy lệnh. Hãy đặt điều kiện có thể kiểm tra từ đầu ra, ví dụ “`npm test` chạy thành công, các bài kiểm thử khác không thay đổi”.
- **Nhiệm vụ theo lịch** (**Cài đặt → Lịch**). Lời nhắc tự chạy một lần tại ngày giờ chọn, hằng ngày, vào các ngày chọn trong tuần hoặc mỗi N phút (từ 5). Mỗi lần có thể tạo cuộc trò chuyện mới trong thư mục đã chọn hoặc thư mục tạm, hoặc dùng cuộc trò chuyện đã chọn. Nếu cuộc trò chuyện bận, đợi cuối lượt. Tin nhắn mang nhãn “Theo lịch: tên”, màn hình không đổi cuộc trò chuyện. Mỗi nhiệm vụ có công tắc, “Chạy ngay” và thời gian chạy lần trước và lần tới. Chỉ chạy khi ứng dụng đang mở. Lần bỏ lỡ không chạy bù. Công tắc chung nằm cùng chỗ.
- **Kết quả công cụ lớn.** Kết quả quá lớn đối với mô hình được lưu nguyên vẹn vào một tệp trong thư mục riêng của cuộc trò chuyện, còn tác nhân nhận phần đầu của nó và đường dẫn tệp rồi đọc phần còn lại theo từng phần. Khi tắt nén tự động, kết quả được đưa nguyên vẹn đến khoảng 20.000 token (một phần tư cửa sổ nếu ngữ cảnh nhỏ hơn), kết quả lớn hơn chỉ hiện chừng đó từ phần đầu, một lô lệnh gọi chiếm tối đa nửa ngữ cảnh, và những kết quả không vừa phần ngữ cảnh còn lại được hiển thị ngắn hơn. Khi bật nén, kết quả dài hơn 50.000 ký tự để lại một bản xem trước ngắn. Trong cuộc trò chuyện, bạn luôn thấy đầy đủ kết quả.
- **Việc nén giữ lại những gì.** Ghim một tin nhắn từ các nút hoặc trình đơn của nó (“Giữ lại khi nén”), và mọi bản tóm tắt sẽ mang nó nguyên từng chữ; một cuộc trò chuyện chứa tối đa 30 tin nhắn được ghim, và cộng lại chúng chiếm nhiều nhất một phần tám ngữ cảnh. Trong **Cài đặt → Tác nhân**, “Giữ gì khi nén” là chỉ dẫn thường trực của bạn về những gì bản tóm tắt giữ nguyên và những gì nó rút gọn; `/compact` kèm văn bản phía sau nêu điều đó cho một lần nén. Bản tóm tắt có một mục cho các manh mối (những điều đã thấy nhưng chưa lần theo) và liệt kê các tệp lưu kết quả lớn. Các tin nhắn bị bản tóm tắt thay thế được lưu đầy đủ trong thư mục của cuộc trò chuyện (bật theo mặc định), và tác nhân được báo nơi tìm chúng.
- **Kiểm tra lệnh chạy nền đã sẵn sàng.** `run_command` nhận `wait_for`, biểu thức chính quy không phân biệt hoa thường để khớp dòng máy chủ in ra khi sẵn sàng (ví dụ `Listening on|ready in`), và `wait_timeout` (mặc định 60 giây, tối đa 600). Lệnh chạy nền còn lời gọi đợi dòng khớp và trả `ready: true` kèm dòng đó và phần cuối đầu ra. Nếu lệnh kết thúc sớm hoặc hết giờ, trả `ready: false` với lý do. Nếu lệnh lỗi ngay sau dòng khớp, chẳng hạn shell nhắc lại câu lệnh trong lỗi, kết quả cũng là `ready: false`. Tác nhân không cần đoán thời gian hoặc đọc đầu ra liên tục.
- **Lệnh chạy nền.** Khi còn lệnh của tác nhân chạy nền, bên dưới ô nhập có “chạy nền: N”. Nó mở danh sách với trạng thái, thời gian, mã thoát, đầu ra và nút “Dừng”. Tác nhân biết lệnh dừng ngay hoặc ở tin nhắn tiếp. Khi đóng ứng dụng mà còn lệnh hoạt động, ứng dụng hỏi xác nhận vì lệnh sẽ dừng cùng bộ máy. Khi tác nhân mô tả ngắn gọn mục đích của một lệnh (“Máy chủ phát triển cho trang web”), phần mô tả đó hiển thị làm tiêu đề của lệnh trong cuộc trò chuyện, danh sách “Lệnh chạy nền” và thẻ phê duyệt, và bản thân lệnh cũng luôn được hiển thị.
- **Câu hỏi chưa được trả lời.** Nếu không trả lời `ask_user` trong thời gian chọn (**Cài đặt → Tác nhân**, mặc định 10 phút, tối thiểu một phút hoặc “Chờ trả lời”), câu hỏi biến mất và tác nhân tự tiếp tục. Cuối lượt, tác nhân nêu giả định của mình. Thẻ câu hỏi có đếm ngược. Việc này không áp dụng cho phê duyệt thao tác.
- **Thông báo Telegram** (**Cài đặt → Thông báo**, mặc định tắt). Cần mã của bot từ @BotFather và ID cuộc trò chuyện. Tác nhân nhận `send_notification` (văn bản, Markdown hoặc HTML Telegram, chuyển thành văn bản thuần nếu lỗi định dạng) và chỉ dẫn thông báo trước thao tác cần phê duyệt, trước câu hỏi và khi xong nhiệm vụ dài. Chỉ dẫn liệt kê công cụ đang cần phê duyệt. Nếu tác nhân chưa báo, ứng dụng thông báo khi hiện câu hỏi hoặc yêu cầu. Ứng dụng gửi tin và mã hóa mã bot như khóa API. Mã không đến tác nhân, trang hay cuộc trò chuyện. “Gửi tin kiểm tra” dùng để kiểm tra cài đặt.
- **Câu hỏi có lựa chọn.** `ask_user` có `options` với 2–6 câu trả lời ngắn. Chúng xuất hiện dưới dạng nút trên thẻ và có phím 1–9 khi con trỏ ngoài ô nhập. Bạn vẫn có thể tự nhập câu trả lời. Trong Telegram, nút xuất hiện dưới tin nhắn. Tác nhân nhận chỉ dẫn đưa ra lựa chọn khi câu trả lời là một trong vài khả năng.
- **Trả lời từ Telegram** (cùng chỗ, “Trả lời tác nhân từ Telegram”, bật). Câu hỏi (`ask_user`) đến dưới dạng tin nhắn có chỗ trả lời hoặc các nút. Câu trả lời được gửi tới tác nhân, trong cuộc trò chuyện có “Đã trả lời từ Telegram”, còn điện thoại nhận “✅ Đã gửi trả lời cho tác nhân”. Nếu chỉ có một câu đang đợi, tin nhắn thường cũng được. `/skip` hoặc `-` để bỏ qua, `/status` xem câu hỏi đang đợi, `/help` (hoặc `/start`) xem trợ giúp. Lệnh không tính là trả lời. Chỉ nhận tin từ cuộc trò chuyện đã chỉ định và khi câu hỏi còn mở. Tin cũ hay trả lời cho câu đã đóng không tới tác nhân. Dùng ID dạng số của cuộc trò chuyện riêng với bot. Ứng dụng chỉ hỏi bot khi còn câu chưa trả lời.
- **Phê duyệt từ Telegram** (cùng chỗ, “Duyệt hành động từ Telegram”, bật). Yêu cầu phê duyệt có “✅ Cho phép”, “❌ Từ chối” và chi tiết hành động (lệnh, đường dẫn hoặc công cụ). Nút chỉ áp dụng cho đúng thẻ còn mở và khi chính bạn nhấn trong cuộc trò chuyện riêng với bot. Trả lời trong ứng dụng xóa nút trên điện thoại. Nút cũ báo câu hỏi đã đóng. Tin nhắn chữ không thể cấp quyền. Nếu cửa sổ ở phía trước, tin nhắn chỉ gửi sau 30 giây và khi bạn chưa trả lời.
- **Thông báo Windows** (**Cài đặt → Thông báo**, bật). Khi cửa sổ thu nhỏ hay ở phía sau, “Xong: cuộc trò chuyện” hiển thị đầu câu trả lời và thời gian lượt. “Tác nhân có câu hỏi” và “Cần phê duyệt” không tự biến mất. Nhấp mở cuộc trò chuyện. Có công tắc theo loại, “Có âm thanh” (tắt) và “Hiện thông báo thử”. Thông báo đến từ chính ứng dụng, với tên và logo của nó, không phải từ trình duyệt vẽ cửa sổ.
- **Gửi tin khi tác nhân làm việc.** Mặc định, tin nhắn đợi bước hiện tại kết thúc và không ngắt suy luận. Nó tới ngay sau lệnh gọi công cụ kế tiếp hoặc tới ngay nếu đang lập kế hoạch. Nếu tác nhân đang viết câu trả lời cuối, tin nhắn bắt đầu lượt sau và không mất. Bật lại cách ngắt ngay trong **Cài đặt → Tác nhân**.
- **Thu hồi tin nhắn.** Trong khi tin nhắn gửi lúc tác nhân làm việc đợi hết bước, nó mang nhãn “đang chờ tác nhân xong bước” và có nút “Thu hồi tin nhắn”. Nút lấy tin ra khỏi cuộc trò chuyện và trả về ô nhập trước khi tác nhân nhận. Nếu tác nhân đã lấy tin, tin vẫn còn và ứng dụng báo đã quá muộn. Cả hai nút, “Lấy lại” và “Gửi ngay”, nằm ngay trên tin nhắn, và tin nhắn được lấy lại sẽ trở về cùng hình ảnh và tệp của nó.
- **Bản nháp trong danh sách.** Cuộc trò chuyện còn văn bản chưa gửi có biểu tượng bút chì, trừ khi đang mở. Tắt trong **Cài đặt → Giao diện**.
- **Tệp của lượt và hoàn tác.** Nếu lượt trả lời đã thay đổi tệp bằng công cụ ghi hoặc sửa, kể cả qua tác nhân phụ, câu trả lời có nút “Tệp của lượt này”. Thẻ thay đổi liên kết các tệp của lượt gần nhất. Cửa sổ liệt kê tệp và phần khác biệt so với trước lượt. Nhấp “Hoàn tác lượt này” hai lần để phục hồi các bản sao bộ máy tạo trước khi ghi và xóa tệp tạo trong lượt. Các lượt sửa tệp sau đó cũng được hoàn tác và cửa sổ cho biết số lượng. Ứng dụng kiểm tra toàn bộ kế hoạch trước. Nếu tệp đã bị một lệnh, trình sửa hoặc bạn thay đổi sau tác nhân, thao tác không bắt đầu và không ghi đè. Cơ chế này không sao chép hay hoàn tác thay đổi do lệnh bảng điều khiển. Tác nhân được thông báo rằng tệp đã được khôi phục.
- **Hoàn tác thay đổi của lệnh** (**Cài đặt → Tác nhân → Thay đổi tệp**, “Sao chép tệp trước lệnh dòng lệnh”, bật). Trước `run_command`, ứng dụng chụp trạng thái tệp dự án vào kho Git ẩn của cuộc trò chuyện, trong thư mục bộ máy (`runtime/<id>/core/shadow.git`). `.git` của dự án giữ nguyên và dự án không cần kho riêng. Sau lệnh, ứng dụng lưu nội dung cũ của tệp đã đổi. Vì vậy, “Hoàn tác lượt này” cũng phục hồi thay đổi do lệnh như trình định dạng, trình tạo hoặc `git checkout`, xóa tệp mới và phục hồi tệp đã xóa. Cần cài Git. Lệnh chạy nền không được theo dõi. Không sao chép thư mục có hơn 20 000 tệp, không tính `node_modules`, `.venv`, `build` và các thư mục tương tự.
- **Duyệt từng đoạn chỉnh sửa** (cùng chỗ, tắt). Trước khi `write_file`, `edit_file` hoặc `multi_edit` sửa một tệp dự án, thẻ hiển thị phần khác biệt chia thành các đoạn. Chọn hoặc bỏ chọn từng đoạn và để lại bình luận cho tác nhân. Chỉ ghi đoạn được chấp nhận và tác nhân biết đoạn nào bị từ chối. “Chấp nhận tất cả” áp dụng cả chỉnh sửa, “Từ chối tất cả” không cho phép. Chỉ áp dụng cho tác nhân chính và mặc định hiện cả ở chế độ toàn quyền.
- **Mất kết nối máy chủ mô hình** (**Cài đặt → Kết nối**, bật). Nếu mạng hoặc máy chủ làm ngắt lượt (không kết nối, kết nối bị đặt lại, hết giờ hay lỗi 5xx), lượt tự tiếp tục sau 10 giây, tối đa ba lần. Có thể đổi số lần và thời gian chờ. Mỗi lần thử được ghi trong câu trả lời bị ngắt. Chưa có thông báo hoàn tất trong lúc đó.
- **Mô hình dự phòng** (cùng chỗ, mặc định “Không có”). Nếu hết số lần thử, lượt tiếp tục bằng hồ sơ chọn từ “Mô hình khác”, gồm địa chỉ, mô hình, nhà cung cấp và khóa. Khóa vẫn không xuất hiện trên trang. Ứng dụng kiểm tra máy chủ chính mỗi phút. Khi máy chủ trả lời, lượt sau dùng lại và có ghi chú trong cuộc trò chuyện.
- **Thành phần ngữ cảnh** (bảng Thống kê) là tiện ích tích hợp `context-breakdown` trong `sim_gui/builtin_extensions`. Nó chạy trong cùng môi trường cách ly như tiện ích của bạn và chỉ thấy ngữ cảnh, trạng thái và thống kê của cuộc trò chuyện. Tắt tại **Cài đặt → Tiện ích mở rộng** (“Tích hợp”). Thanh và các dòng hiển thị tin nhắn, số tin là kết quả công cụ, lược đồ công cụ tích hợp và MCP, lời nhắc hệ thống, danh mục kỹ năng, tệp bộ nhớ (hướng dẫn và ghi chú dự án, sổ ghi chú), phần dự trữ trước khi tự nén và vùng trống. Mở rộng được danh sách công cụ và tệp bộ nhớ. Công cụ chờ `tool_search` hiện riêng vì không tính vào ngữ cảnh. Sau mỗi lượt, bộ máy ước tính và hiệu chỉnh theo phản hồi từ máy chủ. “Đếm chính xác” dùng bộ tách token của máy chủ mô hình (`/tokenize` với llama.cpp và Strata). “Nén ngay” ở cùng chỗ.
- **Tiện ích mở rộng** (**Cài đặt → Tiện ích mở rộng**). “Thành phần ngữ cảnh” và “Dòng thời gian của lượt” được bật sẵn. Có thể tắt nhưng không thể xóa. Khối riêng nằm trong `extensions/<id>` của thư mục dữ liệu, với `extension.json` và `block.js`. Tệp khai báo chọn một hoặc nhiều vị trí: `activity` là bảng Thống kê, `panel` là thẻ Tiện ích ở bảng bên (có thể ghim), `tab` là thẻ riêng cạnh **Mã**, `composer` là một dòng dưới ô nhập. Khối có thể yêu cầu mở thẻ (`AgentSim.openTab()`) nhưng chỉ hiển thị trong khung có tiêu đề của nó. Cửa sổ cách ly (`extension.html`) không có mạng hoặc quyền truy cập ứng dụng, mã xác thực hay tệp. Khối chỉ nhận dữ liệu đã khai báo (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). Cài đặt liệt kê các quyền và tô rõ quyền đọc cuộc trò chuyện. Bật tiện ích mới bằng công tắc của nó. Nút của khối có thể yêu cầu ứng dụng đếm lại ngữ cảnh, đếm chính xác hoặc nén ngữ cảnh của cuộc trò chuyện đang mở. Chỉ thao tác đã khai báo (`actions`) được thực hiện, liệt kê trong “Có thể: …”. Khối có thể có nhiều chế độ xem cho cùng một nội dung (`views`), và bạn chọn một chế độ trên thẻ của khối trong Cài đặt. Có ba ví dụ (`context-bars`, `tool-usage` và `context-line`, một dòng dưới ô nhập mở thẻ riêng khi nhấp) và nút “Sao chép tài liệu cho AI”. [docs/EXTENSIONS.en.md](EXTENSIONS.en.md) mô tả định dạng để AI khác viết khối.
- **Giữ ngữ cảnh giữa các tin** (**Cài đặt → Tác nhân**, bật). Ở chế độ `agent`, một lượt đã xong được giữ nguyên trong lịch sử: các lệnh gọi công cụ, kết quả của chúng và câu trả lời, không có suy luận. Vẫn giữ khi khởi động lại bộ máy. Tác nhân thấy những gì nó thực sự đã làm và những gì công cụ trả về, còn máy chủ mô hình tìm thấy cuộc trò chuyện trong bộ đệm. Ngữ cảnh lớn nhanh hơn, nên nén ngữ cảnh hữu ích với cuộc trò chuyện dài. Khi tắt, lịch sử chỉ giữ văn bản cuối và ngữ cảnh tin nhắn sau nhỏ hơn, nhưng sau vài lượt kiểu “được yêu cầu — xong”, mô hình có thể bắt đầu báo cáo công việc mà nó chưa hề làm. Câu trả lời đến mà không có lệnh gọi công cụ nào được đánh dấu **không gọi công cụ**.
- **Cửa sổ cài đặt.** Kéo góc dưới phải để đổi kích thước. Nút ở tiêu đề hoặc nhấp đúp tiêu đề để phóng to. Kích thước được ghi nhớ. Các thẻ được nhóm vào Ứng dụng, Mô hình, Tác nhân và Công cụ.
- **Tìm trong cài đặt.** Ô trên các thẻ (`Ctrl+F` trong cửa sổ) tìm tên, mô tả và thẻ. Chọn kết quả để mở thẻ và tô sáng cài đặt. Giá trị khác mặc định có “đã đổi” và nút “đặt lại”. Chú giải cho biết mặc định từ ứng dụng hoặc `config.ini` của bộ máy.
- **Chỉ chỗ và sửa.** “Chỉ chỗ” trong bảng trình duyệt cho tác nhân thấy cần sửa gì. Phần tử dưới con trỏ được viền và ghi tên; một cú nhấp đặt lên đó một dấu có số, kèm ô để viết cần sửa gì. Các phím mũi tên đi đến khối bao ngoài, vào trong và sang khối bên cạnh, `Shift`+nhấp thêm một chỗ nữa vào cùng dấu, `Ctrl`+nhấp là nhấp trên chính trang web. Các dấu có thể nằm trên nhiều trang khác nhau; chúng chờ cạnh ô nhập và đến tác nhân trong một tin nhắn, với tin nhắn của bạn làm lời chung. Tác nhân nhận mỗi chỗ kèm bộ chọn, HTML, kiểu dáng, các tệp CSS và số dòng, cùng ảnh nếu mô hình xem được ảnh. Những gì đã nhập vào các ô không bao giờ được đọc, và ảnh có hiện nội dung đó ở lại với bạn. Khi một lượt đã thay đổi tệp, câu trả lời hiện mỗi chỗ trước và sau, kèm nút khôi phục các tệp; để làm vậy, trang của máy tính này được tải lại, còn trang của trang web khác thì không. Không cần? **Cài đặt → Trình duyệt** ẩn nút này.
- **Làm mẫu một lần.** “Ghi lại” trong bảng trình duyệt ghi những gì bạn làm trên các trang: bạn mở, nhấp, viết và chọn gì, bằng lời, ngay bên cạnh trang. “Dừng” kết thúc việc ghi; trong suốt thời gian đó, một dải đỏ cho biết đang ghi. Sau đó hãy nói ngắn gọn bạn đã làm gì (“tải hóa đơn của tháng trước”): mô hình xem các bước một lần và đánh dấu những gì không thuộc việc đó và những gì thay đổi mỗi lần. Những gì bạn đã nhập không được cho nó xem. Bạn cũng có thể tự làm tất cả bằng tay. Bước đã gác sang một bên quay lại chỉ với một cú nhấp. Từ đó thao tác là một nút trong **Thao tác** (thanh bên), một lịch hoặc một lệnh như `/invoice`, và ứng dụng tự lặp lại nó mà không cần mô hình, trong một thẻ riêng.
  - **Những gì thay đổi.** Một bước có thể viết đúng nội dung lúc làm mẫu, một ngày tự dịch chuyển (tháng này, tháng trước, hôm qua), điều bạn nói lúc bắt đầu, dòng tiếp theo của một tệp, một giá trị từ **Bí mật**, hoặc hỏi bạn mỗi lần.
  - **Mật khẩu, khóa, mã PIN, mã dùng một lần và số thẻ không được ghi lại.** Ứng dụng nhận ra chúng theo loại và tên của ô, và theo dạng của nội dung được viết. Mật khẩu nằm trong “Bí mật” của bạn được lấy từ đó; mật khẩu khác được hỏi tại máy tính mỗi lần.
  - **Trang web đã thay đổi.** Sau mỗi bước, ứng dụng kiểm tra xem kết quả có giống lúc làm mẫu không. Khi không chắc đó vẫn là cùng một chỗ, nó dừng lại và hỏi, kèm ảnh: “Bây giờ trông giống nó là chỗ này. Đây có phải là nó không?” Câu hỏi hiện trong cuộc trò chuyện, trong cửa sổ “Thao tác”, trong Telegram và trong mọi kênh có thể trả lời. Câu trả lời “có” được ghi nhớ; với “Không, để tôi chỉ”, bạn tự nhấp vào chỗ đó. “Tự thử trước, chỉ hỏi khi không được” (ở thao tác, tắt) cho phép nó lấy chỗ trông giống mà không hỏi. Trang của một trang web khác với lúc làm mẫu không nhận được gì cho đến khi bạn nói đó vẫn là trang web ấy; khi đó bạn tự nhập lại mật khẩu một lần. Những gì đã nhập trên trang và các khung của trang web khác được che trong mọi ảnh.
  - **Trước khi thanh toán, gửi, xóa hoặc đồng ý với điều khoản, ứng dụng sẽ hỏi**, dù ai đã khởi động nó và quyền là gì, và cho biết trên trang web nào, ai bắt đầu lần chạy và đã đưa cho nó những gì. Ứng dụng nhận ra các bước như vậy qua chữ trên nút, qua những gì được gửi đến trang web và qua khiên của bước; các bước gửi thông tin có sẵn khiên bật. Nút có thể mang bất kỳ tên nào, vì vậy hãy xem lại các khiên. Chỉ nút mới tính là câu trả lời, không phải lời viết, và không bao giờ từ một nhóm trò chuyện. Bước kiểm tra “Tôi không phải robot” do bạn thực hiện. Một số trang web cấm thao tác tự động: hãy xem quy định của họ.
  - **Tác nhân** có thể liệt kê các thao tác, khởi động một thao tác (khi bạn phê duyệt, như với mọi lệnh gọi) và đọc các bước bằng lời dễ hiểu để mô tả chúng hoặc viết script bằng bất kỳ ngôn ngữ nào. **Một tệp** mang thao tác sang máy tính khác, không kèm bí mật, thư mục, ảnh hay bất cứ thứ gì bạn đã nhập; tệp của người khác chỉ chạy sau khi bạn đã xem các bước và địa chỉ của nó.
  - **Tệp** được đặt vào thư mục bạn đã chọn, hoặc vào thư mục Tải xuống. Loại tệp khác với lúc làm mẫu, chương trình, tài liệu có macro hoặc tệp chỉ dẫn cho tác nhân chỉ được đặt vào đó nếu bạn đồng ý.
  - **Trong khi bạn ghi, thẻ trình duyệt là của bạn.** Tác nhân làm tiếp trong một thẻ riêng.
  - Không cần? **Cài đặt → Trình duyệt** cũng ẩn được tính năng này.
- **Danh sách thả xuống của trang** mở ngay trong bảng: trình duyệt vẽ chúng trong một cửa sổ riêng, nên ảnh của bảng không có chúng.
- **Thẻ phía trên cuộc trò chuyện.** Thẻ trình duyệt và thay đổi nằm cố định ở một bên, bên trái sau **Mã** hoặc sát cạnh phải. Chọn trong **Cài đặt → Giao diện → Thẻ phía trên cuộc trò chuyện** hoặc menu của thẻ. Dùng “Ghim bên trái” hoặc “Ghim bên phải” cho thẻ tác nhân phụ hay tiện ích. Thẻ ngừng cuộn theo các thẻ khác và mất nút đóng. “Bỏ ghim” đưa nó về chỗ cũ. Tác nhân phụ được ghim theo tên trong mọi cuộc trò chuyện. Danh sách thẻ ghim và nút bỏ ghim nằm trong cùng cài đặt.
- **Xem thay đổi trong thẻ.** Nút có khung trong bảng “Thay đổi” hoặc phần khác biệt đang mở đưa thay đổi lên thẻ trên cuộc trò chuyện. Bên trái là tệp phiên hoặc Git và số dòng, bên phải là phần khác biệt của tệp đã chọn chiếm hết chiều rộng. Danh sách theo dõi thay đổi mới và phần khác biệt cập nhật khi tệp đổi. Nếu bật “Mở thay đổi trong thẻ” (**Cài đặt → Giao diện**), “Xem thay đổi” cũng mở thẻ đó. Thẻ giữ nguyên khi đổi cuộc trò chuyện và hiển thị thay đổi của cuộc mới.
- **Bộ đệm KV cho từng cuộc trò chuyện** (**Cài đặt → Kết nối**, “Slot llama.cpp”, tắt). Mỗi cuộc giữ slot riêng trên máy chủ (`id_slot` trong yêu cầu). Tác nhân phụ lấy slot trống rồi đến slot của cuộc lâu chưa mở. Khi hết slot, cuộc lâu nhất nhường slot. Dùng `llama-server -np 4` để có nhiều slot. Ngữ cảnh được chia cho các slot (mỗi slot có `ctx-size / np`), trừ khi chạy với `--kv-unified`. Ứng dụng hỏi máy chủ số slot (`/props` → `total_slots` hoặc `/slots`), không dựa vào tên nhà cung cấp. Máy chủ không báo slot (ví dụ Strata) vẫn nhận yêu cầu như trước. Số slot xuất hiện trong “Thành phần ngữ cảnh”.
- **Kích thước cửa sổ.** Cửa sổ mở ở vị trí và kích thước khi đóng. Nếu đã phóng to, nó mở ở trạng thái phóng to. Ứng dụng kiểm tra vị trí theo các màn hình đang kết nối. Cửa sổ ít nhất 640×420, không lớn hơn màn hình và nằm trọn trên đó. Nếu màn hình bị ngắt, cửa sổ chuyển vào giữa màn hình chính.

## Hỏi về màn hình

Nhấn `Ctrl+Alt+S` trong bất kỳ chương trình nào, hoặc chọn “Hỏi về màn hình” trong menu của biểu tượng khay. Màn hình tối đi một chút:

- **Nhấp** chọn cửa sổ dưới con trỏ, được làm sáng từ trước. Con lăn hoặc mũi tên lên và xuống chuyển từ cửa sổ sang một phần của nó và ngược lại.
- **Kéo** chọn một hình chữ nhật, **Enter** chọn cả màn hình, **Esc** hoặc nhấp chuột phải để hủy. `Tab` chuyển giữa các cửa sổ mà không cần chuột.

Một thẻ nhỏ hiện cạnh phần bạn đã chọn. Nhập câu hỏi, hoặc nhấn “Đây là gì?”, “Sửa thế nào?”, “Dịch” hoặc “Sao chép văn bản” (văn bản cũng vào bảng nhớ tạm). Câu trả lời được viết ngay tại đó. “Tiếp tục trong cuộc trò chuyện” mở cuộc trao đổi trong ứng dụng; đóng thẻ sẽ dừng câu trả lời còn đang viết.

- **Những gì được xem.** Màn hình chỉ được xem khi bạn nhấn phím. Ảnh được giữ trong thư mục của cuộc trò chuyện và không ở đâu khác. Nếu bạn không hỏi gì thì không có gì được giữ lại.
- **Ảnh đi đâu.** Nếu mô hình không nằm trên máy tính hay trong mạng của bạn, thẻ sẽ hỏi trước khi ảnh đầu tiên được gửi đến máy chủ đó và ghi nhớ khi bạn đồng ý. Mật khẩu và khóa trong ảnh không được ẩn: ký hiệu giữ chỗ và mục “Khóa” chỉ có tác dụng với văn bản. **Cài đặt → Phím tắt** liệt kê các máy chủ bạn đã đồng ý và có thể cho hỏi lại.
- **Ai xem.** Mô hình của cuộc trò chuyện mới. Nếu nó không xem được ảnh, mô hình chọn trong **Cài đặt → Phím tắt → Ai xem màn hình** sẽ xem thay, một trong các “Mô hình khác”.
- **Nó được làm gì.** Đó là một cuộc trò chuyện tạm, các công cụ của nó chỉ đọc cho đến khi bạn mở nó trong ứng dụng.
- **Phím.** Đổi hoặc tắt trong **Cài đặt → Phím tắt**. Nếu chương trình khác đang giữ phím này, hoặc nó gõ ra một chữ trong một bố cục bàn phím của bạn (`Ctrl+Alt` là `AltGr`), ứng dụng cho biết điều đó và đề nghị một phím còn trống.
- **Trò chơi.** Trong trò chơi chiếm trọn màn hình, ảnh được chụp ngay và thẻ chờ đến khi bạn thoát trò chơi.
- **Wayland và macOS.** Hệ thống hỏi cần chụp gì. Phím cũng do hệ thống cấp: hãy gán một phím cho `python main.py --screen` trong cài đặt bàn phím của hệ thống; lệnh này hiện trong **Cài đặt → Phím tắt**.

Dấu “+” cạnh ô nhập đặt một ảnh như vậy vào tin nhắn bạn đang viết.

## Thống kê và các bảng

**Thống kê mọi cuộc trò chuyện** (**Cài đặt → Thống kê**. Tắt trang trong **Giao diện → Trong cuộc trò chuyện**). Trong 7, 30 hoặc 90 ngày, xem số lượt, token đọc và viết, thời gian, tỷ lệ lời nhắc lấy từ bộ đệm máy chủ và phần bộ đệm mất đi. Biểu đồ theo ngày cho thấy token đọc/viết, thời gian, lượt hoặc bộ đệm và có chú giải ở mỗi cột. Bảng theo mô hình hiển thị lượt, token, thời gian, token/giây của cả lượt và bộ đệm. Xem các lượt dài nhất và cuộc dùng nhiều token nhất. Nhấp để mở đúng câu trả lời. Chỉ tính tác nhân chính theo dữ liệu đã lưu với từng câu trả lời. Câu trả lời có trước lúc ghi token chỉ tính thời gian. Từ phiên bản này, câu trả lời lưu mô hình. Câu cũ dùng mô hình của cuộc trò chuyện.

**Dòng thời gian của lượt** là tiện ích tích hợp có thẻ riêng trên cuộc trò chuyện; có thể tắt ở **Cài đặt → Tiện ích mở rộng**. Trước hết, nó nói bằng lời vì sao lượt kéo dài như vậy: lượt chờ điều gì lâu nhất và bước nào lâu nhất. Bên dưới là một thanh duy nhất, trong đó mỗi giây của lượt được tính đúng một lần, nên các phần cộng lại thành 100%. Phía dưới nữa, lượt được hiện theo một trong hai chế độ xem, chọn trong **Cài đặt → Tiện ích mở rộng**:

- **Đơn giản**, chế độ thường dùng, liệt kê các bước của lượt: tên, kéo dài bao lâu và một thanh ở đúng vị trí trong thời gian. Các bước ngắn liên tiếp gộp thành một dòng. Mở dòng đó hoặc một tác nhân phụ để xem bên trong có gì, rồi quay lại bằng đường dẫn phía trên danh sách. “Lâu nhất” sắp xếp các bước theo độ dài. Kéo chuột qua các mốc thời gian để xem kỹ hơn một phần. Thanh nhạt màu là bước chạy song song với việc khác, không làm chậm lượt.
- **Chi tiết** cho tác nhân và từng tác nhân phụ một dải riêng. Bước đủ rộng để đọc được là một khối có tên; nhiều bước ngắn gộp lại là một làn sóng, trong đó màu càng cao thì càng tốn nhiều thời gian. Nhấp vào một làn sóng hoặc kéo chuột qua một phần để phóng to cho đến khi mỗi bước có tên; Ctrl và con lăn, `+`, `−` và các phím mũi tên cũng dùng được. Khoảng chờ bạn kéo dài được vẽ ngắn hơn thực tế, với thời lượng thật ghi trên đó. Các dấu phía trên dải cho biết công cụ bị lỗi và bộ nhớ đệm máy chủ bị mất. Bên dưới các dải là những bước lâu nhất của phần đang hiện và tỷ lệ lời nhắc của từng tác nhân lấy từ bộ nhớ đệm máy chủ.

Cả hai chế độ xem đều cho biết máy chủ mất bộ nhớ đệm khi nào và vì sao: đó là lúc nó đọc lại những gì đã đọc ở yêu cầu trước. Các lượt của cuộc trò chuyện được liệt kê ở bên cạnh, kèm câu hỏi, ngày và thời lượng. Khoảng nghỉ sau khi máy chủ từ chối (429 và tương tự) được ghi rõ như vậy. Trong lượt có hơn 600 bước, các bước ngắn ở phần đầu được ghi gộp lại và không mất giây nào.

Dưới ô nhập có vòng mức dùng ngữ cảnh, token và tốc độ. Nhấp để mở thống kê gồm ngữ cảnh, thời gian làm việc, tốc độ, token đầu vào và đầu ra, số lệnh gọi và thay đổi tệp. Thời gian làm việc gồm cả thời gian chờ công cụ hoặc phê duyệt. Tốc độ chỉ tính thời gian tạo, không tính chờ hay đọc lời nhắc.

Với Strata, khối “Máy chủ mô hình” lấy dữ liệu `/metrics`. Nó hiển thị mô hình đang làm gì (đọc lời nhắc có phần trăm và thanh, suy luận hoặc viết), tốc độ tạo và đọc lời nhắc, tỷ lệ bản nháp được chấp nhận và lượt trúng bộ đệm, tải GPU, bộ nhớ video, CPU, RAM và biểu đồ tốc độ. Giai đoạn cũng có trong dòng trạng thái dưới ô nhập. Dữ liệu cập nhật mỗi 1,5 giây khi làm việc. Máy chủ không có `/metrics` ít được hỏi và không hiện khối.

Nhà cung cấp “Auto” hỏi `/health`. Nếu có `"service": "strata"`, bộ máy dùng cách làm với Strata và gửi `reasoning_effort` (low/medium/high, hoặc `none` khi không suy luận). Nếu không, địa chỉ có `/v1` được coi là llama.cpp như trước. Bảng hoạt động hiện nhà cung cấp và mức suy luận.

**Thông số tạo** nằm trong **Cài đặt → Tạo**. Trên cùng có mẫu cài sẵn (“Mặc định máy chủ”, “Chính xác”, “Cân bằng”, “Sáng tạo”, chỉ đổi nhiệt độ, top-p, top-k và min-p) và tóm tắt dữ liệu gửi mỗi yêu cầu. Bên dưới là “Độ ngẫu nhiên”, “Lặp”, “Độ dài và khả năng lặp lại”. Mỗi tham số có thanh trượt, giá trị chính xác và “giá trị riêng”. Khi tắt, tham số không được gửi và hàng hiện giá trị máy chủ màu xám (llama.cpp và Strata lấy từ `/props`). “Nâng cao” cho nhập trường JSON khác và kiểm tra khi nhập. Không thể đổi `messages`, `model`, `tools`, `stream`. Giá trị đã đặt đi vào nội dung mọi yêu cầu (lượt chính, lập kế hoạch, tác nhân phụ và tiếp tục sau “Dừng suy luận”) và thay giá trị của bộ máy. Hệ số phạt lặp được gửi cả dưới `repetition_penalty` và `repeat_penalty` (tên của llama.cpp). Áp dụng từ tin nhắn sau mà không khởi động lại.

“Mỗi lần một yêu cầu mô hình” (**Cài đặt → Kết nối**, mặc định bật) xếp hàng việc tạo từ mọi cuộc trò chuyện, tác nhân phụ và giai đoạn gửi đến cùng một máy chủ, qua tệp khóa chung trong thư mục dữ liệu. Bên dưới ô nhập có “Đang chờ mô hình rảnh”. Danh sách mô hình và kiểm tra trạng thái không cần chờ.

Khi bắt đầu phiên, ứng dụng lấy kích thước ngữ cảnh từ máy chủ. Với llama.cpp và Strata, nó lấy `/props` hoặc `/slots` để biết kích thước đã cấp, không dùng `n_ctx_train` trong danh sách mô hình. Máy chủ khác dùng `/v1/models` và Ollama dùng `/api/show`.

Cuộc trò chuyện bám đáy đến khi bạn cuộn lên, rồi bám lại khi trở xuống. Mở lệnh gọi, tải ảnh hoặc tăng chiều cao ô nhập không làm mất bám.

Bạn có thể xem phần hiển thị của khối mã `svg` và `html`. Nút cạnh “Sao chép” thay mã bằng kết quả, có ảnh động và tập lệnh. Khung cách ly (`sandbox="allow-scripts"`, không chung nguồn) không truy cập được cửa sổ, mã xác thực hay dịch vụ HTTP cục bộ và chỉ tải được tài nguyên HTTPS.

Menu **Tùy chọn** bên dưới ô nhập có hai công tắc “Lập kế hoạch trước” và “Nghiên cứu chuyên sâu” (ở chế độ `agent`) cùng tùy chọn “Lời nhắc hệ thống” của cuộc trò chuyện, và số trên nút menu cho biết có bao nhiêu mục trong đó đang bật: nghiên cứu và lời nhắc hệ thống đã chọn. “Lập kế hoạch trước” bật hoặc tắt giai đoạn lập kế hoạch riêng từ tin nhắn tiếp theo mà không cần khởi động lại bộ máy. Kế hoạch có bước `planning` riêng giữa các lệnh gọi. Con số trong **Cài đặt → Tác nhân** vẫn là giá trị dự phòng. Cũng có thể tắt tự phát hiện ở đó.

Khi câu trả lời xong, nội dung trước văn bản cuối (văn bản trung gian, suy luận, lệnh gọi) thu gọn thành “Công việc · thời gian · N lệnh gọi”. Nhấp để mở. Đóng thẻ tệp đã thay đổi bằng dấu × và hiện lại bằng nút ở đầu cuộc trò chuyện.

Nút ghim đưa thẻ hiện tại ra cạnh cuộc trò chuyện. Ghim được nhiều thẻ. Mũi tên trong tiêu đề đặt thẻ ở bên trái hoặc bên phải.

## Công cụ, MCP và quyền

**Cài đặt → Công cụ** hiển thị mọi công cụ cùng mô tả, tìm kiếm và công tắc. Ứng dụng lấy và lưu đệm danh sách từ bộ máy ở chế độ nền, không tạo cuộc trò chuyện. Bộ máy vẫn trả lời nếu máy chủ mô hình tắt.

**Cài đặt → Khóa:**

- **Tệp.** Các tệp và thư mục đóng với AI. Mô hình đám mây không bao giờ thấy nội dung, mô hình của riêng bạn chỉ thấy khi bạn cho phép. Mọi yêu cầu đều được kiểm tra trước khi gửi, không chỉ các công cụ của tác nhân ([docs/LOCKS.en.md](LOCKS.en.md)). Tác nhân vẫn có thể thêm dòng vào tệp `.env` đã đóng mà không thấy nội dung: một thẻ cho bạn xem từng dòng.
- **Bí mật.** Ghi tên đăng nhập, mật khẩu hoặc mã thông báo một lần, dưới một cái tên riêng. Mô hình chỉ thấy tên nhưng vẫn dùng được giá trị: ứng dụng tự đặt giá trị vào chỗ và hỏi bạn trước. Văn bản đến từ đâu không quan trọng: tệp, lệnh, máy chủ qua SSH hay trang web. Giá trị chưa được ghi ở đây thì không được ẩn. Trong câu trả lời của công cụ, trên màn hình của chính bạn tên cũng đứng thay cho giá trị, và nhấp vào tên sẽ hiện giá trị (có công tắc ngay tại đó để tắt). Cuộc trò chuyện lưu ra tệp chỉ chứa tên, không bao giờ chứa giá trị. Xem tệp như mô hình thấy: cho thấy trong tệp phần nào sẽ được ẩn, phần nào còn lại, và cho phép bạn sửa.

**Cài đặt → Thiết bị** (tắt cho đến khi bạn bật):

- **Thêm.** Máy chủ qua SSH, bằng khóa của chính bạn và không phải cài gì lên đó; máy tính ở gần, bằng sáu chữ số giống nhau trên hai màn hình; điện thoại, bằng mã QR (Termux trên Android, iSH trên iPhone); máy tính ở mạng khác, bằng lệnh kèm dòng ghép nối hoặc mã mà nó hiển thị. Tác nhân cũng có thể xin thêm thiết bị, chẳng hạn từ ảnh chụp màn hình, còn bạn quyết định.
- **Tác nhân làm gì ở đó.** Chạy lệnh trên một thiết bị hoặc cả một nhãn (“kiểm tra tất cả web”), theo dõi lệnh dài, đọc, ghi và sao chép tệp. Mỗi lệnh gọi hiện một thẻ ghi đúng các thiết bị, cả khi toàn quyền; trang của thiết bị cho phép tắt điều đó với các cuộc trò chuyện toàn quyền. Chỉ có thể trả lời các thẻ này tại máy tính, không phải từ trang điện thoại hay kênh. Thiết bị đã tắt trong danh sách vẫn ở đó cùng mọi cài đặt, và không việc gì được làm trên nó, dù ai yêu cầu.
- **Màn hình của thiết bị.** Lúc đầu là đóng; trên trang của thiết bị, ở mục “Màn hình của thiết bị này”, hãy chọn “Xem” hoặc “Xem và điều khiển”. Khi đó tác nhân thấy màn hình ấy và có thể dùng chuột, bàn phím ở đó: đọc điều chương trình báo và bấm nút mà không lệnh nào bấm được. Qua SSH cũng được: máy đó chỉ cần có Python. Ở màn hình đó phải đăng nhập cùng người dùng ấy; màn hình đang khóa thì không thấy gì. Hoạt động đầy đủ trên Windows và Linux dùng X11. Cho Wayland (chỉ xem, cần có `grim`) và cho Mac thì đã viết, nhưng chưa thử trên máy thật. Mỗi lần xem và mỗi bước đều có thẻ hỏi bạn, thẻ cho thấy trên ảnh cú bấm chuột sẽ rơi vào đâu, cho đến khi bạn cho phép trong cuộc trò chuyện. Trong lúc tác nhân xem, trên màn hình đó có một bảng báo với nút dừng mọi thứ ngay lập tức; khi có người ở đó dùng chuột hoặc bàn phím, tác nhân sẽ chờ. Điều tác nhân thấy nằm ngay trong câu trả lời: ảnh được gửi cho mô hình của cuộc trò chuyện và được giữ cùng cuộc trò chuyện trên máy này, không ở máy kia.
- **Những gì ở lại đây.** Tệp đã khóa không bao giờ được sao chép sang thiết bị, dự án đã đóng hỏi về từng lệnh gọi, còn bí mật được giấu chỉ đến các thiết bị ghi trên thẻ của nó.
- **Nhật ký và Kết nối.** Đã làm gì, ở đâu và bằng chương trình nào; cổng, các mạng mà nó lắng nghe, Bluetooth và kiểm tra tất cả. Cổng chỉ mở khi bạn đang thêm máy tính hoặc điện thoại và khi trong danh sách còn có chúng.

**Cài đặt → Máy chủ MCP:**

- Ứng dụng đi kèm ba máy chủ. **network** cho tác nhân truy cập Internet qua `http_request` (nội dung trang dưới dạng văn bản đã lọc bỏ phần thừa, JSON, chuyển hướng, proxy và phiên dùng cookie), `dns_lookup` và `check_internet`. Máy chủ này được bật sau khi hoàn tất thiết lập ở lần chạy đầu tiên, trừ khi bạn bỏ chọn nó trong phần thiết lập. **browser** điều khiển Chrome hoặc Edge của bạn. Bạn có thể theo dõi hoạt động của trình duyệt ở bảng bên phải. **desktop-pilot** có thể quan sát và thao tác trên màn hình nền của Windows và Linux. Hai máy chủ này chỉ được bật khi bạn chọn chúng.
- **Địa chỉ cục bộ.** Các công cụ mạng chỉ mở một dịch vụ trên máy tính này hoặc trong mạng nội bộ của bạn (bộ định tuyến, NAS, máy chủ mô hình cục bộ) khi bạn cho phép. Lần đầu tác nhân cần một địa chỉ như vậy, một thẻ sẽ hiện địa chỉ và yêu cầu: chọn “Cho phép một lần”, “Cho phép trong phiên” hoặc “Luôn cho phép địa chỉ này”. Các địa chỉ luôn được cho phép và những địa chỉ bạn tự thêm (`nas.local`, `192.168.1.20:8080` hoặc cả một mạng như `192.168.1.0/24`) được liệt kê trong **Cài đặt → Quyền → Địa chỉ cục bộ**, nơi bạn cũng có thể xóa chúng. Ở chế độ Toàn quyền truy cập, tác nhân không hỏi. Địa chỉ siêu dữ liệu đám mây luôn bị chặn ở mọi chế độ.
- Thêm máy chủ bằng biểu mẫu hoặc dán JSON có khóa `mcpServers`. Có thể chỉnh sửa, xóa và khôi phục máy chủ.
- Xem trạng thái, lỗi và công cụ của mỗi máy chủ. Khởi động lại áp dụng cho phiên hiện tại. Nếu không có phiên, máy chủ được kiểm tra trong nền.
- Thời gian khởi động. Tin nhắn đầu tiên chờ máy chủ mới tối đa 15 giây và không chờ máy chủ đã biết: công cụ của nó có ngay, và lệnh gọi sẽ chờ máy chủ. Với máy chủ chậm, hãy nhập thời gian của riêng bạn trong cài đặt của nó (“Chờ khởi động bao lâu”).
- Chọn “Không hỏi” cho một công cụ hoặc cho phép toàn bộ máy chủ. Nếu đã cho phép máy chủ, có thể bỏ chọn một công cụ để nó vẫn hỏi.
- Đặt quy tắc theo từng lệnh gọi khi tham số khớp chính xác.

Tạo quy tắc từ thẻ phê duyệt với **Luôn cho phép công cụ này** hoặc **Luôn cho phép lệnh gọi này**. Quy tắc mới có hiệu lực ngay trong phiên đang chạy, không cần khởi động lại. Cài đặt lưu trong Desktop và giữ nguyên tệp của bộ máy.

Dùng **Luôn từ chối** trên thẻ để chặn cả công cụ, các lệnh cùng phần đầu (`run_command(git push*)`) hoặc đường dẫn này. Quy tắc vào `deny` (**Cài đặt → Quyền**), có hiệu lực ngay trong mọi phiên đang chạy và từ chối lệnh gọi hiện tại.

**Hook** (**Cài đặt → Hook**, tắt) là lệnh riêng của bạn mà ứng dụng chạy trên máy tính này trước hoặc sau khi tác nhân dùng công cụ. Chọn công cụ từ danh sách có ô tìm kiếm: danh sách gồm công cụ của chính tác nhân và của các máy chủ MCP đang kết nối, hoặc chọn “Mọi công cụ”. Cũng có thể tự viết quy tắc dưới dạng biểu thức chính quy cho tên công cụ (`write_file|edit_file`, `mcp__github__.*` cho mọi công cụ của một máy chủ MCP). “Thử” chạy lệnh một lần với một lệnh gọi mẫu và cho thấy nó trả lời gì và tác nhân sẽ nhận được gì. Hook không nhận gì từ mạng; để khởi động tác nhân từ chương trình khác, hãy dùng webhook. Lệnh chạy ở thư mục dự án, nhận JSON qua đầu vào chuẩn (`event`, `tool`, `args` và `result` sau lệnh gọi). Trước lệnh gọi, mã 0 cho phép tiếp tục. JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` có thể quyết định hoặc đổi tham số. Mã 2 từ chối với lý do trong stderr. Sau lệnh gọi, mã 2 gửi stderr cho tác nhân sửa, ví dụ khi trình kiểm tra mã lỗi. Với mã 0, `{"message": "..."}` cũng được gửi. Khi gặp mã khác hoặc hết giờ, ứng dụng báo rồi tiếp tục. “allow” không vô hiệu hóa quy tắc từ chối. Xem mô tả đầy đủ ở cùng thẻ.

**Kết nối đã lưu** (**Cài đặt → Kết nối**). Mỗi kết nối nhớ địa chỉ, khóa, mô hình, kích thước ngữ cảnh, suy luận, tham số tạo và cách định tuyến OpenRouter của riêng nó, nên một lần nhấp là chuyển được, chẳng hạn, giữa OpenRouter và mô hình trên máy của bạn. Chế độ, quyền và công cụ vẫn giữ nguyên. Kết nối bạn có từ trước trở thành kết nối đầu tiên trong danh sách. “Lưu thành mới…” giữ những gì đang có trong các ô dưới một tên riêng; nếu bạn đã nhập địa chỉ của máy chủ khác, khi lưu ứng dụng hỏi đó là kết nối mới hay vẫn là kết nối ấy đã chuyển chỗ. Máy chủ mô hình, mô hình của riêng bạn, các bước ở lần chạy đầu tiên, hồ sơ hay tệp cài đặt không bao giờ ghi đè một kết nối: chúng chuyển sang kết nối có máy chủ đó, hoặc thêm một kết nối. Khóa được giữ cùng kết nối của nó và không được gửi đến máy chủ nào khác.

Cuộc trò chuyện giữ kết nối của mình. Menu mô hình dưới ô nhập liệt kê các mô hình theo kết nối; chọn ở đó chỉ đổi cuộc trò chuyện này, và trước khi bạn chọn, menu cho biết mô hình mới sẽ đọc lại bao nhiêu phần của cuộc trò chuyện và có phải nén nó hay không. “Dùng” trong Cài đặt áp dụng cho các cuộc trò chuyện mới và những cuộc bạn chưa chọn gì. Nhiều cuộc trò chuyện có thể làm việc với các máy chủ khác nhau cùng lúc. Nếu bạn xóa một kết nối, các cuộc trò chuyện đã dùng nó cho biết điều đó và tiếp tục bằng kết nối đang dùng. Webhook, tác vụ trong hàng đợi hoặc khối của sơ đồ có nêu một mô hình vẫn hỏi đúng máy chủ mà mô hình đó được nêu cùng.

**Hồ sơ cài đặt** (**Cài đặt → Hồ sơ**). Lưu cài đặt kết nối và tác nhân với tên như “Cục bộ, một slot” hoặc “Đám mây, nhanh”. Áp dụng bằng một lần nhấp trong cài đặt hoặc bộ chọn dưới ô nhập. Dấu sao cho biết cài đặt đã đổi sau khi áp dụng. Hồ sơ có máy chủ, mô hình, thông số tạo, chế độ, tác nhân phụ, MCP, giới hạn và bản sao khóa API mã hóa, không đi vào trang. Áp dụng hồ sơ giống như đổi cài đặt. Các cuộc trò chuyện dùng cấu hình mới từ tin nhắn sau.

**Công cụ MCP chạy nền** (**Cài đặt → Máy chủ MCP**, tắt). Mỗi công cụ nhận `run_in_background` như lệnh nền trong bảng điều khiển, và tác nhân nhận hướng dẫn ngắn. Lệnh gọi được kiểm tra và phê duyệt như thường. Quy tắc, “Không hỏi” và thẻ chỉ thấy tham số công cụ. Lệnh tự chạy, tác nhân nhận ngay số nhiệm vụ và tiếp tục. Khi xong, kết quả được gửi như lệnh chạy nền. Lệnh gọi hiện dưới ô nhập cùng tác vụ nền (“MCP máy chủ/công cụ …”) và có “Dừng”. `task_output`, `task_wait` và `task_stop` dùng được ở đây. Lệnh chưa xong bị hủy sau một giờ. Hình ảnh không được lưu trong kết quả nền, nên dùng lệnh gọi thường nếu cần ảnh. `ask_user` không chạy nền. Công tắc có hiệu lực từ tin nhắn tiếp theo khi bộ máy khởi động lại.

**Cài đặt → Quyền** thiết lập chế độ và các quy tắc riêng `allow`, `ask`, `deny` theo định dạng `run_command(git status*)`. Quy tắc từ chối được ưu tiên cao hơn các quy tắc khác. Quy tắc về một tệp cũng áp dụng cho lệnh có nhắc đến tệp đó hoặc thư mục của nó: ứng dụng sẽ hỏi về lệnh như vậy ngay cả khi các lệnh được cho phép, và từ chối nếu quy tắc cấm đọc.

Các công cụ của tác nhân:

| Công cụ | Hành động |
| --- | --- |
| `agent_pause` | Chờ tối đa 300 giây mỗi lần, không quá 900 giây mỗi lượt. Cuộc trò chuyện hiện đồng hồ đếm ngược và nút “Tiếp tục ngay”. Dừng sẽ ngắt quá trình chờ. |
| `mcp_restart`, `mcp_status` | Khởi động lại và xem trạng thái các máy chủ MCP đã chọn mà không cần khởi động lại tác nhân. |
| `session_mcp` | Kết nối máy chủ MCP riêng trong thời gian phiên chạy: tập lệnh Python trong các thư mục dự án hoặc địa chỉ HTTP trên `localhost`, loopback và mạng riêng. Các lệnh add, restart, disable, remove chỉ áp dụng cho máy chủ do phiên này tạo. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Sổ ghi chú chung: tìm kiếm theo từ khóa, đọc toàn bộ theo từng trang, sửa chính xác một đoạn, viết thêm, đổi tên. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Chỉ trong chế độ “Nghiên cứu”: chạy nhiều truy vấn cùng lúc, đọc các trang dưới dạng văn bản đã làm sạch và lưu những điều tìm được kèm trích dẫn ở ngoài ngữ cảnh. Xem “Nghiên cứu”. |
| `send_notification` | Gửi tin nhắn tới điện thoại qua bot Telegram của người dùng: trước thao tác cần phê duyệt, trước câu hỏi hoặc khi hoàn tất nhiệm vụ dài. Chỉ khả dụng khi bật thông báo. |

## Chương trình bảo mật

**Cài đặt → Bug bounty** (tắt) đặt giới hạn cho việc kiểm thử bảo mật được cho phép, dù là chương trình bug bounty hay kiểm tra theo hợp đồng: được chạm vào gì, từ đâu, với tốc độ nào, kèm nhật ký những gì đã làm. Ứng dụng không thêm công cụ tấn công; giới hạn áp dụng cho những công cụ bạn đã có. Mỗi chương trình gắn với các thư mục dự án. Cuộc trò chuyện, tác nhân phụ, sơ đồ, lịch chạy và webhook của các thư mục đó tuân theo chương trình; cuộc trò chuyện ở thư mục khác không nhận thấy gì.

- **Mục tiêu và loại trừ**, mỗi dòng một mục: `example.com` (chỉ chính nó), `*.example.com` (các tên miền phụ, không gồm chính nó), địa chỉ và mạng con, cổng, các trang dưới một địa chỉ. Loại trừ luôn mạnh hơn. **Địa chỉ phụ trợ** (tài liệu, kho gói, CDN) chỉ được đọc. “Lấy từ tệp hoặc danh sách” điền danh sách từ văn bản dán vào, bảng CSV của HackerOne, tệp dự án Burp hoặc một danh sách chương trình mở, và cho xem trước những gì tìm thấy. “Thử một địa chỉ” cho biết quy tắc quyết định thế nào và theo dòng nào.
- **Từ đâu và thế nào.** Chọn máy này hoặc các thiết bị khác của bạn, đặt số yêu cầu mỗi giây cho mỗi máy chủ, các header và User-Agent, cho biết có được dùng máy quét không, và viết bằng lời những gì không được làm. Sau năm lỗi liên tiếp, mục tiêu được nghỉ một phút; nếu lần thử tiếp theo cũng hỏng, ứng dụng sẽ hỏi bạn.
- **Áp dụng ở đâu.** Máy chủ mạng, trình duyệt, lệnh và các máy chủ MCP của bạn ra ngoài qua cổng riêng của ứng dụng, nên địa chỉ ngoài chương trình không mở được ở đó. Lệnh đi vòng qua proxy (`nmap`, `ssh`) hoặc chạy trên thiết bị khác sẽ hỏi bạn và hiện mục tiêu trên thẻ, kể cả ở chế độ “Toàn quyền truy cập”. Không thể chắc chắn giữ được một chương trình bỏ qua proxy mà ứng dụng không biết: thẻ “Áp dụng ở đâu” nói rõ điều này.
- **Trong cuộc trò chuyện**, một huy hiệu cho biết chương trình và thiết bị. Khi một địa chỉ bị từ chối, dưới câu trả lời có thông báo kèm nút thêm nó vào danh sách phụ trợ. Chỉ bạn mới nhấn được nút đó.
- **Nhật ký.** Mọi thao tác mạng và mọi lần từ chối: ai, từ đâu và dòng nào quyết định. Lọc theo cuộc trò chuyện, lần chạy hoặc vòng, và lưu thành CSV hay JSON Lines.
- **Phát hiện** là một thẻ của bảng bên trong các cuộc trò chuyện của chương trình. Tác nhân ghi vào đó những gì tìm thấy, kèm các bước và bằng chứng (cookie và khóa được ẩn). Bạn chấm điểm theo CVSS 4.0 hoặc 3.1, xác nhận, rồi sao chép báo cáo theo mẫu của HackerOne, Bugcrowd hoặc Intigriti, hoặc lưu JSON, SARIF hay tệp nén. Không gì được gửi đi đâu.
- **Ẩn mục tiêu khỏi mô hình đám mây**: mô hình trên máy chủ của người khác thấy chỗ giữ chỗ thay cho địa chỉ mục tiêu, còn công cụ nhận địa chỉ thật.

Chi tiết, bằng tiếng Anh: [docs/SECURITY_PROGRAMS.en.md](SECURITY_PROGRAMS.en.md).

## Nghiên cứu

**Nghiên cứu** là chế độ dành cho những câu hỏi cần dẫn nguồn. Tác nhân chạy nhiều truy vấn cùng lúc, đọc các trang tìm được, ghi chú kèm trích dẫn rồi trả lời với liên kết đến tài liệu đã đọc. Bạn có thể bật hoặc tắt chế độ này trong menu **Tùy chọn** bên dưới ô nhập (ở chế độ `agent`) hoặc trong **Cài đặt → Nghiên cứu chuyên sâu**, nơi cũng có các hồ sơ và dịch vụ tìm kiếm. Thay đổi có hiệu lực từ tin nhắn tiếp theo.

- **Hồ sơ** xác định mục đích nghiên cứu. Ứng dụng có sẵn sáu hồ sơ: Tổng quát, Kỹ thuật, Khoa học, So sánh, Tin tức và OSINT. Trong hồ sơ, bạn mô tả mục đích bằng lời của mình và chọn độ sâu (Nhanh, Thường hoặc Sâu) để quyết định số nguồn và số vòng tìm kiếm. Bạn cũng chọn dạng câu trả lời (Trả lời ngắn, Báo cáo chi tiết, Bảng so sánh hoặc Mẫu của bạn), nguồn tích hợp sẵn, trang web ưu tiên và trang bị loại trừ, ngôn ngữ tìm kiếm, có đọc tệp của dự án trước khi tìm trên web hay không và có lưu thêm câu trả lời vào tệp trong thư mục `research` của dự án hay không. Bạn có thể sửa hồ sơ có sẵn, khôi phục bằng một nút hoặc thêm hồ sơ riêng. Khi bật nghiên cứu, menu “Tùy chọn” hiển thị hồ sơ đang dùng để bạn đổi ngay mà không cần mở cài đặt.
- **Kế hoạch nghiên cứu.** Trước lần tìm kiếm đầu tiên trong một cuộc trò chuyện, tác nhân hiện một thẻ: nó hiểu câu hỏi của bạn thế nào, sẽ làm rõ những gì, các truy vấn đầu tiên, giả định của nó và nơi nó sẽ tìm. Hãy nhấn **Bắt đầu**, chọn độ sâu khác cho lần nghiên cứu này hoặc viết điều cần thay đổi. Việc tìm kiếm không hoạt động cho đến khi bạn trả lời. Các câu hỏi sau trong cùng cuộc trò chuyện không có thẻ, trừ khi tác nhân thấy đó là chủ đề mới. Kế hoạch này cũng được gửi tới Telegram và các kênh của bạn, nơi một câu trả lời sẽ bắt đầu nghiên cứu hoặc thay đổi nó. Nếu đã đặt thời gian chờ cho câu hỏi của tác nhân và hết thời gian đó, tác nhân tiếp tục theo kế hoạch của mình. Các lần chạy không có người dùng (lịch, webhook, sơ đồ) không có kế hoạch. Công tắc “Hiện kế hoạch tìm kiếm trước” trong hồ sơ sẽ tắt tính năng này.
- **Dịch vụ tìm kiếm** là nơi tác nhân tìm kiếm. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub và Stack Overflow được tích hợp sẵn và không cần khóa. Dịch vụ dùng “cho mọi truy vấn” sẽ trả lời theo mặc định. Nếu chọn “khi tác nhân chỉ định”, dịch vụ chỉ trả lời trong trường hợp đó. Trong mỗi hồ sơ, hãy đánh dấu các dịch vụ tích hợp sẵn mà bạn muốn dùng.
- **Dịch vụ riêng** có địa chỉ chứa `{query}` tại vị trí chèn từ khóa. Đó có thể là máy chủ SearXNG của bạn (`http://127.0.0.1:8080/search?q={query}&format=json`), một API trả phí hoặc chức năng tìm kiếm riêng của một trang web. Có sẵn biểu mẫu điền thông tin cho SearXNG, Brave Search, Tavily, Google, Kagi và Exa. Các dấu giữ chỗ khác gồm `{count}`, `{freshness}`, `{lang}` và `{key}`. Nếu giá trị của dấu giữ chỗ bị bỏ trống, tham số tương ứng sẽ không được gửi. Phản hồi có thể là JSON, nguồn cấp Atom hoặc RSS, hoặc một trang kết quả. Với JSON, ứng dụng tự tìm danh sách kết quả. Bạn cũng có thể chỉ định các trường trong “Chi tiết yêu cầu và phản hồi”. Nút “Kiểm tra” chạy một truy vấn và hiển thị kết quả nhận được. Các dịch vụ riêng dùng cho mọi truy vấn sẽ trả lời trước, còn dịch vụ tích hợp sẵn là phương án dự phòng.
- **Khóa.** Khóa của dịch vụ được bảo vệ khi lưu trữ, giống như khóa API. Khóa chỉ được gửi đến máy chủ của chính dịch vụ đó, kể cả khi dịch vụ chuyển hướng sang nơi khác. Cả trang web lẫn tác nhân đều không thấy khóa.
- **Công cụ.** Trong chế độ này, tác nhân dùng được `web_search` (tối đa sáu truy vấn mỗi lần gọi đến dịch vụ mặc định hoặc các dịch vụ được chỉ định, có thể chọn khoảng thời gian và ngôn ngữ), `read_pages` (đọc tối đa tám trang cùng lúc dưới dạng văn bản đã làm sạch hoặc chỉ lấy những đoạn liên quan đến câu hỏi), `research_note` và `research_notes`. Đây là các công cụ chỉ đọc nên không yêu cầu phê duyệt. Tác nhân đọc được tệp PDF nếu môi trường Python của ứng dụng đã cài gói `pypdf`. Các máy chủ MCP của bạn vẫn dùng được.
- **Chỉ mở địa chỉ tác nhân đã thấy.** `read_pages` chỉ mở địa chỉ từng xuất hiện trong kết quả tìm kiếm, trên trang tác nhân đã đọc, trong kết quả của công cụ khác hoặc trong tin nhắn của bạn. Địa chỉ do mô hình tự đặt ra sẽ bị từ chối. Một trang web không thể dẫn tác nhân vào mạng cục bộ của bạn. Địa chỉ trong mạng đó chỉ được mở khi chính bạn cung cấp. Các trang web bị loại trừ sẽ không được liệt kê hay mở.
- **Ghi chú kèm trích dẫn.** `research_note` ghi lại điều tìm được, địa chỉ nguồn và nguyên văn trên trang. Ứng dụng đối chiếu trích dẫn với nội dung trang và báo cho tác nhân nếu không tìm thấy đoạn đó. Ghi chú được lưu ngoài ngữ cảnh, trong thư mục cuộc trò chuyện (`research-notes.json`), nên vẫn còn sau khi ngữ cảnh được thu gọn. Sau đó tác nhân được nhắc đọc lại ghi chú.
- **Nguồn.** Cuộc trò chuyện đã nghiên cứu sẽ có thẻ **Nguồn** trong bảng bên. Thẻ liệt kê mọi trang tác nhân đã đọc, kèm các dấu: đã đọc, có dùng trong câu trả lời, bao nhiêu ghi chú trích trang đó và bao nhiêu trích dẫn của chúng được tìm thấy trên trang (✓) hay không (✗). Trang mà ghi chú nhắc tới nhưng chưa từng được đọc cũng được đánh dấu. Bên dưới là các ghi chú kèm trích dẫn và các truy vấn đã gửi. Nhấp vào một nguồn để mở trang trong trình duyệt; “Sao chép dạng Markdown” và “Lưu vào tệp” xuất toàn bộ danh sách thành tài liệu có liên kết.
- **Liên kết chưa từng xuất hiện.** Nếu câu trả lời chứa liên kết chưa từng xuất hiện trong quá trình nghiên cứu, một thông báo trong cuộc trò chuyện sẽ liệt kê liên kết đó để bạn kiểm tra.
- **Đích đến của yêu cầu.** Truy vấn được gửi tới các dịch vụ bạn đã chọn và các trang được tải từ máy tính này. Nếu không đánh dấu dịch vụ nào, tác nhân sẽ nghiên cứu bằng các tệp của dự án và máy chủ MCP của bạn.

## Tác nhân còn làm được gì

Mỗi tính năng dưới đây có chỗ của nó trong Cài đặt, ghi trong ngoặc cùng với việc nó có được bật sẵn hay không. Ô tìm kiếm trong Cài đặt tìm thấy chúng theo tên và theo từ “Thử nghiệm”, tên trang nơi chúng từng nằm. Trang đó chỉ hiện khi thực sự có gì đang được thử.

### Câu trả lời

- **Tổng kết trung thực** (Cài đặt → Tác nhân, bật). Một dòng dưới mỗi câu trả lời cho biết chính ứng dụng đã ghi nhận gì về lượt đó, bất kể câu trả lời khẳng định điều gì: đã kiểm tra sau lần sửa cuối (và bao nhiêu bài kiểm thử đạt), kiểm tra không đạt, kiểm tra diễn ra trước lần sửa cuối, các sửa đổi chưa được kiểm tra, không rõ kết quả, hoặc câu trả lời bị cắt ngang. Được tính là kiểm tra: các chương trình kiểm thử, linter, kiểm tra kiểu và build đã biết, kiểm tra riêng của dự án, và các lệnh bạn liệt kê ở đó; chỉ sửa tài liệu thì không cần. Khi không thể biết kiểm tra kết thúc ra sao, dòng này nói đúng như vậy thay vì đoán. Bấm vào dòng để xem mọi sửa đổi và lần kiểm tra theo thứ tự, mỗi mục dẫn tới lệnh gọi của nó trong cuộc trò chuyện; dưới câu trả lời cuối có nút yêu cầu tác nhân kiểm tra hoặc sửa. Không hỏi mô hình nào nên không tốn gì. “Báo cho tác nhân khi các sửa đổi chưa được kiểm tra” (tắt) tự làm việc đó, một lần cho mỗi tin nhắn của bạn. Cũng dòng này được gửi tới các kênh thông báo, vào trạng thái của lần chạy qua webhook (trường `facts`) và lên các khối của sơ đồ.
- **Kiểm tra trước khi trả lời** (Cài đặt → Tác nhân). Mỗi dự án có các lệnh cho biết công việc có ổn không, ví dụ `ruff check .` và `pytest -q`; hãy đặt chúng từ trình đơn của cuộc trò chuyện (“Kiểm tra của dự án…”) hoặc tại đó. Không có lệnh nào thì không có kiểm tra. Khi tác nhân kết thúc một lượt trong dự án đó (mặc định chỉ khi nó đã sửa tệp), ứng dụng chạy chúng theo thứ tự trước khi lượt được coi là xong. Nếu một lệnh hỏng, đầu ra của nó được gửi cho tác nhân để sửa rồi kiểm tra lại, tối đa số lần bạn cho phép; sau đó câu trả lời mang kết quả, và thông báo, hàng đợi cùng webhook đều chờ kết quả ấy. Dòng là địa chỉ `http(s)` là phần kiểm tra của riêng bạn: ứng dụng gửi dự án và các tệp đã đổi tới đó dưới dạng JSON và coi `{"ok": false, "output": "…"}` là thất bại. Các lệnh là của bạn và chạy với quyền của bạn; mô hình không bao giờ viết chúng, và chúng không nằm trong tệp cài đặt.
- **Bỏ các chữ nước ngoài lạc vào câu trả lời** (Cài đặt → Tạo, tắt). Mô hình cục bộ đôi khi chèn một từ tiếng Trung, một từ chữ Kirin hoặc dấu phẩy toàn chiều rộng vào câu trả lời viết bằng ngôn ngữ khác. Ứng dụng nhận ra những từ như vậy dựa trên những gì bạn viết trong cuộc trò chuyện: hệ chữ bạn dùng để viết là của bạn, nên người đọc tiếng Trung vẫn giữ chữ Hán. Trích dẫn từ cuộc trò chuyện, bản dịch sau dấu hai chấm, mã và một dòng riêng được giữ nguyên. “Chỉ báo cho tôi” liệt kê những gì tìm thấy bên dưới câu trả lời. “Loại bỏ” cắt câu trả lời ngay trước từ đó và để mô hình viết tiếp từ chỗ ấy: từ đó không vào cuộc trò chuyện lẫn lịch sử, và dấu câu toàn chiều rộng được đổi thành dấu thường ngay tại chỗ. Từ mà mô hình viết lại ở đúng chỗ đó sẽ được giữ, và thông báo dưới câu trả lời nêu rõ điều này.
- **Chữ cái trông giống hệt trong lệnh gọi.** Với “Loại bỏ”, một lệnh gọi có tên tệp hoặc câu lệnh chứa chữ cái của bảng chữ khác trông giống các chữ bên cạnh (`соnfig.py` với chữ “о” Kirin) sẽ bị giữ lại một lần, kèm tên có lẽ đã được định viết. Gửi lại đúng lệnh gọi đó thì nó được chạy, cũng như lệnh gọi cho tệp thật sự có tên như vậy.
- **Cách viết tiếp câu trả lời bị cắt.** “Bằng chính câu trả lời” cần máy chủ có thể viết tiếp một câu trả lời đã bắt đầu, như llama.cpp: không phải đọc lại gì. “Bằng ghi chú cho mô hình” dùng được với mọi máy chủ. Thống kê đếm những từ như vậy theo từng mô hình.
- **Nén cuộc trò chuyện dài nhanh hơn** (Cài đặt → Tác nhân, tắt). Khi ngữ cảnh được nén, mô hình viết bản tóm tắt phần cũ hơn của nó. Thông thường mô hình nhận phần đó như một cuộc trò chuyện riêng, và máy chủ mô hình đọc nó từ đầu. Khi bật tùy chọn này, mô hình được hỏi ở cuối yêu cầu gần nhất của chính cuộc trò chuyện: máy chủ đang giữ cuộc trò chuyện trong bộ nhớ đệm chỉ đọc câu hỏi, và bộ nhớ đệm của cuộc trò chuyện vẫn nguyên. Nếu ngữ cảnh không còn chỗ, hoặc mô hình gọi công cụ thay vì viết, bản tóm tắt được viết theo cách thông thường. Bước nén trong cuộc trò chuyện cho biết cách nào đã được dùng và bao nhiêu token được đọc lại. Hoạt động khi bật nén tự động và với /compact.
- **Trợ giúp của mô hình mạnh hơn** (Cài đặt → Mô hình khác, tắt). Công việc chạy trên mô hình của bạn; khi nó bị kẹt, ứng dụng đề nghị hỏi một mô hình mạnh hơn. Ứng dụng dựa vào những gì chính nó ghi nhận, không dựa vào lời của câu trả lời: cùng một kiểm tra thất bại ba lần dù lần nào cũng có thay đổi (số lỗi giảm dần được coi là tiến triển), năm lệnh gọi liên tiếp thất bại, cơ chế chống lặp đã hỏi, kiểm tra của dự án hết lượt thử, hoặc một mục tiêu ba lần bị đánh giá là chưa đạt mà không có gì thay đổi. Chính mô hình cũng có thể xin, và bạn cũng vậy, từ trình đơn của cuộc trò chuyện. Thẻ cho biết hỏi mô hình nào, vì sao, giá khoảng bao nhiêu và đã chi bao nhiêu trong hạn mức tháng, và mở đúng văn bản sẽ được gửi đi: bản tóm tắt tối đa khoảng 12 nghìn token gồm nhiệm vụ, những gì đã thử, lỗi cuối cùng, các thay đổi và các đoạn tệp, luôn không có bí mật, bất kể các cài đặt khác. Mô hình mạnh hơn không chạy và không sửa gì; lời khuyên được thêm vào cuối cuộc trò chuyện dưới dạng một dòng thu gọn, nên máy chủ của bạn giữ được bộ đệm, rồi mô hình của bạn làm tiếp. Sau hai lời khuyên cho một nhiệm vụ, tác nhân được yêu cầu ngừng thử và nói thẳng nó bị kẹt ở đâu. Hãy chọn mô hình (bất kỳ mô hình nào trong “Mô hình khác”; máy chủ của riêng bạn không tốn gì), khi nào hỏi (hỏi bạn mỗi lần, tự động trong hạn mức, hoặc chỉ khi bạn yêu cầu trong cuộc trò chuyện; khi không có ai trước máy tính thì chỉ chế độ “tự động” hỏi) và hạn mức cho mỗi cuộc trò chuyện, ngày và tháng tính bằng đô la, hoặc bằng số lần hỏi mỗi ngày với mô hình không rõ giá. Khi tính năng này bật, hạn mức cũng áp dụng cho các mô hình trả phí mà tác nhân tự gọi. Số tiền đã chi hiện trong chi phí của cuộc trò chuyện và ở một dòng riêng trong thống kê.

### Tác vụ, trình theo dõi và điện thoại

- **Hàng đợi tác vụ** (Cài đặt → Lịch, bật). Mục “Tác vụ” ở thanh bên chứa danh sách tác vụ mà tác nhân làm lần lượt, mỗi tác vụ trong một cuộc trò chuyện riêng: nội dung (có thể bắt đầu bằng lệnh của riêng bạn), thư mục dự án, mô hình và chế độ quyền. Bắt đầu ngay hoặc vào giờ đã đặt rồi rời đi: tác vụ thất bại được ghi lại và tác vụ tiếp theo bắt đầu, còn tác vụ mà tác nhân xin cấp quyền được gác lại cho bạn trong khi hàng đợi chạy tiếp; cả hai quy tắc đều có thể đổi thành “dừng và chờ”. Bản tóm tắt cho biết kết quả từng tác vụ (đã xong, đang chờ bạn, thất bại), kèm “Trả lời” và “Thử lại”. Hàng đợi chạy khi ứng dụng đang mở và được giữ qua các lần khởi động lại; tác vụ đang chạy lúc ứng dụng đóng sẽ được đánh dấu là đã dừng.
- **Bảng tác vụ** (Cài đặt → Lịch, bật). Thẻ còn lại của “Tác vụ” hiển thị các cuộc trò chuyện theo cột, tùy việc đang làm: trong hàng đợi, đang làm (kèm công cụ đang chạy và danh sách việc của tác nhân dưới dạng thanh tiến độ), đang chờ bạn, đã xong (kèm số tệp đã đổi và kết quả kiểm tra của dự án). Có thể trả lời yêu cầu cấp quyền ngay trên thẻ nếu thẻ hiện đủ những gì sẽ chạy; lệnh dài hoặc lệnh gọi MCP có đối số thì cấp quyền trong cuộc trò chuyện. Bấm thẻ nào cũng mở cuộc trò chuyện của nó.
- **Trình theo dõi** (Cài đặt → Lịch, bật). Mục “Trình theo dõi” ở thanh bên chứa những gì ứng dụng tự để mắt đến: một trang hoặc một chỗ trên trang, một nguồn tin, một giá trị trong câu trả lời JSON, một thư mục, máy chủ có trả lời hay không, một lệnh, một công cụ của máy chủ MCP của bạn. Mã đơn giản xem và so sánh, suốt ngày đêm khi ứng dụng còn mở, và chỉ báo cho bạn khi điều bạn yêu cầu xảy ra: trong ứng dụng, trong Telegram và các kênh khác của bạn, bằng một tác vụ cho tác nhân, một sơ đồ hoặc một thao tác bạn đã làm mẫu. Hoặc nhờ tác nhân tạo trong một cuộc trò chuyện mới: nó tìm nguồn, đọc nguồn, và chỉ khi đó trình theo dõi mới được thiết lập. Xem [WATCHERS.en.md](WATCHERS.en.md).
- **Trang cho điện thoại** (Cài đặt → Điện thoại, tắt). Ứng dụng phục vụ một trang nhỏ trong mạng nội bộ của bạn (cổng 8765 nếu bạn không đổi): các cuộc trò chuyện và việc mỗi cuộc đang làm, yêu cầu cấp quyền cần trả lời, tin nhắn cho tác nhân, dừng một lượt, các tệp đã đổi và khôi phục tệp của một lượt. Trên điện thoại, mở địa chỉ hiện ở đó hoặc mã QR của nó rồi nhập mã ghép nối: sáu chữ số, dùng được trong năm phút và cho một điện thoại. Điện thoại đã ghép nối tiếp tục được cho vào đến khi bạn thu hồi quyền tại đó; “Điện thoại chỉ được xem” từ chối mọi thay đổi từ điện thoại. Trang dùng HTTP thường và dành cho mạng riêng của bạn, không phải internet: đừng chuyển tiếp cổng của nó.

### Học tập

**Học tập** (Cài đặt → Lịch, bật) mở từ thanh bên: đó là một thẻ chứa các khóa học của bạn.

- **Mục tiêu và kế hoạch.** Hãy viết mục tiêu bằng lời của bạn, cho biết trình độ, mỗi bài học dài bao lâu, mỗi tuần học được mấy ngày và ngày cần học xong nếu có; giáo trình của bạn cũng thêm được ngay tại đó. Người lập kế hoạch sắp xếp các bước theo tuần. Kế hoạch cho biết những gì bạn sẽ làm được, những gì khóa học không đem lại và ai đánh giá bạn đã làm được hay chưa: chính ứng dụng, một mô hình hay chỉ bạn. Bạn có thể bỏ một bước, báo rằng mình đã biết phần đó hoặc nêu mong muốn để lập lại kế hoạch, rồi bắt đầu học.
- **Những gì bạn đã biết.** Chọn “Kiểm tra xem tôi biết gì” làm trình độ, hoặc nhấn vào đó bên dưới kế hoạch, và tối đa 10 bài tập ngắn sẽ cho thấy bạn đang ở đâu. Bài kiểm tra bắt đầu từ giữa kế hoạch, sang phần khó hơn sau câu trả lời đúng và lùi gần phần đầu sau câu trả lời sai. “Tôi không biết” cũng là một câu trả lời tốt, “Tôi nghĩ vậy” giữ bước đó trong kế hoạch, và đáp án đúng được hiện ở cuối. Những gì màn hình không thấy được, chẳng hạn hợp âm có vang rõ hay không, thì ứng dụng hỏi bằng lời. Kết quả cho biết phần nào ra khỏi kế hoạch, phần nào học nhanh hơn và phần nào mới; bạn có thể đưa lại hoặc bỏ bất kỳ bước nào, và chưa có gì thay đổi cho đến khi bạn nhấn “Bắt đầu học”. Phần chưa được hỏi chỉ được coi là “có lẽ đã nắm”: các bài học đầu hỏi về nó một lần, và nếu chưa được thì bước đó lại vào kế hoạch. Trong một khóa học đang học dở, “Kiểm tra xem tôi đang ở đâu” làm điều tương tự sau một thời gian nghỉ và đưa lại những gì đã quên.
- **Ai chuẩn bị bài học.** Một đội ngũ, trong đó mỗi vai trò có thể dùng một mô hình riêng: Giáo viên giải thích phần mới, Người soạn bài ra bài tập kèm lời giải và gợi ý, Người kiểm tra giải các bài tập đó mà không xem đáp án, còn ứng dụng tính lại mọi thứ có thể tính được. Bài tập nào không đạt, hoặc có thể trả lời mà chẳng cần học gì, sẽ bị loại bỏ; “Bài tập không qua kiểm tra” liệt kê bài đó kèm lý do. Bài học tiếp theo được chuẩn bị ngay sau bài học trước, khi không có cuộc trò chuyện nào đang chạy. Mô hình chạy trên máy của bạn suy nghĩ về từng bài tập nên cần vài phút cho bài học đầu tiên, vì vậy bài đó ngắn.
- **Bài học.** Trước tiên bạn ôn lại những gì vừa quay lại, sau đó thử đoán trước khi phần mới được giải thích, rồi luyện tập: chọn, điền chỗ trống, tính, sắp xếp theo thứ tự, ghép câu từ các mảnh, nối cặp, giải thích, viết trọn câu trả lời. Số bài tập tùy theo nhịp độ của bạn, và thẻ bài học cho biết sẽ mất bao lâu. “Chắc chắn” và “Tôi nghĩ vậy” quyết định khi nào bài tập quay lại; “Tôi không biết”, gợi ý hoặc lời giải đã mở khiến bài tập quay lại sớm hơn.
- **Giáo viên** thấy bài học, những gì bạn đã viết và cuộc trao đổi giữa hai bên. Giáo viên giải thích mọi điều bạn hỏi, kể cả trước khi bạn trả lời; ở chỗ đáp án có dấu ___, và chỗ đó sẽ được điền khi bạn trả lời hoặc mở lời giải. “Chi tiết” bên dưới một lỗi sai giải thích điều nằm sau lỗi đó. Nếu câu trả lời của bạn đúng và chỉ viết khác với đáp án, Giáo viên sẽ công nhận, và câu đó không bị tính là sai.
- **Bài học khác, mong muốn khác.** “Bài học khác” trên thẻ bài học soạn một bài về chủ đề bạn chọn, kèm mong muốn nếu có. Trong “Mong muốn cho khóa học”, bạn có thể viết bất cứ lúc nào điều cần thay đổi hoặc bổ sung. Người lập kế hoạch cho thấy những bước nào sẽ thêm vào, những bước nào sẽ bỏ đi và từ đó mọi bài học sẽ theo điều gì; không có gì thay đổi trước khi bạn bấm “Áp dụng”.
- **Ghi chú của tôi.** Hãy bôi đen văn bản trong bài học rồi bấm “Vào ghi chú”, hoặc tự viết một ghi chú. Ghi chú có thể được đưa vào bài học, nơi nó trở thành vài bài tập, hoặc được trao đổi với tác nhân trong một cuộc trò chuyện riêng.
- **Thế nào là đã nắm.** Một bước bạn làm đúng vào hai ngày khác nhau mà không cần gợi ý; nắm vững khi bạn làm đúng thêm một lần nữa sau một tuần. Đoán trúng thì không tính.
- **Giới hạn và riêng tư.** Những gì có thể gây hại cho người khác hoặc chính bạn, như điện lưới, khí đốt, thuốc hay vũ khí, chỉ được dạy về mặt lý thuyết. Khóa học có thể được chia sẻ dưới dạng tệp: gồm kế hoạch và bài tập, không kèm câu trả lời, ghi chú, mong muốn, giáo trình hay mô hình của bạn. Mọi thứ được lưu trên máy tính của bạn, và những gì gửi đến mô hình đám mây đều đi qua đúng những khóa áp dụng cho các cuộc trò chuyện của bạn.

### Tài liệu, trang web và mô hình

- **Thư viện dự án** (Cài đặt → Nghiên cứu chuyên sâu, bật). Mục “Thư viện” ở thanh bên chứa các tài liệu để tác nhân trả lời: PDF, Word (`.docx`), văn bản, Markdown và trang web (được tải lại mỗi ngày hoặc mỗi tuần nếu bạn muốn). Thêm tệp hoặc thư mục, thả tệp vào cửa sổ hoặc dán địa chỉ; mỗi tài liệu được chia thành các đoạn giữ nguyên số trang và tiêu đề. Khi đã có tài liệu, tác nhân có `library_search`, `library_read` và `library_list`; nó trích dẫn phần đã dùng dưới dạng `[1]`, và các đoạn được trích hiện dưới câu trả lời kèm tài liệu và trang. Có thể tìm theo từ (không cần mô hình), theo nghĩa (vectơ từ địa chỉ embedding kiểu OpenAI do bạn nêu, như llama.cpp với `--embedding` hoặc Ollama), hoặc cả hai; cửa sổ có ô để thử. Thư viện được lưu cùng dữ liệu ứng dụng, mỗi thư mục dự án một thư viện; PDF quét không có văn bản thì không đọc được.
- **Đọc trang web qua Chrome ẩn** (Cài đặt → Nghiên cứu chuyên sâu, tắt). `http_request` của máy chủ **network** có thêm tham số `render`: trang được mở trong một Chrome ẩn (hoặc Edge, Chromium) chạy các script của trang, dành cho trang trả về trống hoặc đòi JavaScript. Mô hình được dặn thử không dùng nó trước. Mọi yêu cầu của trang, kể cả script, khung và chuyển hướng, đều qua cùng bước kiểm tra địa chỉ như yêu cầu của chính tác nhân: siêu dữ liệu đám mây luôn bị chặn, máy này và mạng nội bộ chỉ khi bạn cho phép; tên miền do chính bước kiểm tra phân giải, lại từ đầu cho mỗi kết nối. Chrome khởi động khi có trang đầu tiên như vậy, không dùng card đồ họa, và đóng sau hai phút không dùng. Với `session_id`, cookie được giữ giữa các lần gọi như vậy, tách khỏi cookie thông thường. Thay cho Chrome tích hợp, bạn có thể nhập địa chỉ máy chủ của riêng mình có API của Firecrawl (`leanpage serve`, Firecrawl) và khóa của nó: khi đó ứng dụng kiểm tra địa chỉ trang, còn những gì trang tải về do máy chủ của bạn kiểm tra.
- **Mô hình cho máy tính này, do tác nhân gợi ý** (Cài đặt → Máy chủ mô hình, bật). Tác nhân có hai công cụ: một công cụ cho biết mô hình nào phù hợp với máy tính này và những gì đã có sẵn, công cụ kia tải xuống một mô hình và khởi động nó. Việc tải xuống chờ bạn chấp thuận, và thẻ hiển thị kích thước cùng thư mục. Các công cụ này có trong những cuộc trò chuyện bắt đầu sau khi bạn bật; công cụ của một cuộc trò chuyện không đổi giữa chừng.

### An toàn

- **Ẩn bí mật khỏi mô hình** (Cài đặt → Khóa → Bí mật, tắt). Khóa, mã thông báo và mật khẩu trong nội dung gửi cho mô hình được thay bằng ký hiệu giữ chỗ. Mô hình làm việc với chúng mà không thấy giá trị; trước khi đưa giá trị vào lệnh, trang web hoặc tệp mới, ứng dụng sẽ hỏi bạn. Được ẩn: các định dạng khóa đã biết, giá trị của các thiết lập có tên như PASSWORD hoặc api_key, và danh sách của riêng bạn. Theo mặc định, điều này chỉ áp dụng cho các mô hình ngoài máy tính này và mạng cục bộ của nó; bạn có thể bật cho cả mô hình cục bộ. Một ghi chú dưới câu trả lời cho biết đã ẩn bao nhiêu giá trị.
- **Hỏi khi dữ liệu có thể bị rò rỉ** (Cài đặt → Quyền, tắt). Cuộc trò chuyện đã đọc nội dung bên ngoài (web, MCP, trình duyệt) và chạm vào dữ liệu riêng tư (`.ssh`, `.env`, khóa) sẽ hỏi trước lệnh gọi gửi thứ gì đó ra ngoài, dù có toàn quyền hay không.
- **Chống các lệnh giấu trong văn bản** (Cài đặt → Quyền, tắt). Trang web, kết quả tìm kiếm, kết quả MCP và tệp đã đọc đến mô hình giữa các dấu nói rằng đó là dữ liệu, không phải chỉ dẫn. Điều này giảm nguy cơ mô hình làm theo một lệnh giấu trong đó, nhưng không loại trừ hẳn.
- **Khóa nghiêm ngặt** (Cài đặt → Khóa, tắt). Trong khi lệnh của tác nhân chạy, chính hệ thống không cho mở các tệp đã đóng. Xem [LOCKS.en.md](LOCKS.en.md).

## Bộ nhớ và hướng dẫn

**Bộ nhớ** (ở thanh bên) là những gì tác nhân giữ qua các cuộc trò chuyện: thông tin về bạn và các dự án của bạn, các thông tin đã kiểm chứng về công cụ, lỗi và bài học rút ra. Mỗi ghi chú cho biết nó đến từ cuộc trò chuyện và dự án nào, được viết khi nào và đã giúp ích bao nhiêu lần. Các thẻ hiện ghi chú về bạn và ghi chú chung, ghi chú của dự án đang mở, ghi chú không dùng hơn 90 ngày và ghi chú trước đây.

- **Ghi chú có hiệu lực bao lâu.** Luôn luôn, đến một ngày nhất định, hoặc chỉ cho tác vụ của một cuộc trò chuyện; nhấp vào thời hạn để đổi. Ghi chú cho một tác vụ chỉ thấy được trong cuộc trò chuyện của nó và kết thúc khi cuộc trò chuyện bị xóa hoặc im lặng 14 ngày.
- **Lỗi thời.** Ghi chú được đánh dấu lỗi thời, bị tác nhân thay thế hoặc đã qua ngày của nó sẽ chuyển vào **Trước đây**. Tác nhân không còn thấy nó, bạn có thể khôi phục, và nó bị xóa sau số ngày mà thùng rác giữ các cuộc trò chuyện. “Xóa vĩnh viễn” xóa ngay lập tức.
- **Dưới câu trả lời.** Một dòng thu gọn, chẳng hạn “Từ bộ nhớ: 2 ghi chú”, nêu những ghi chú tác nhân đã đọc trọn vẹn và những ghi chú đính kèm vào tin nhắn của bạn có từ ngữ đi vào câu trả lời. Ở đó bạn có thể đánh dấu một ghi chú là lỗi thời hoặc nói rằng nó không dành cho dự án này. Tắt dòng này trong **Cài đặt → Tác nhân**.
- **Hai ghi chú về cùng một điều.** Khi tác nhân viết một ghi chú giống một ghi chú cũ, nó được báo điều đó và tự giải quyết. Những gì nó để lại, trang hiện cạnh nhau. Ghi chú luôn có hiệu lực và đã hơn nửa năm được hỏi lại một lần, chỉ trên trang này.
- **Dọn gọn** gửi các ghi chú cho mô hình của cuộc trò chuyện trong một yêu cầu, và mô hình chỉ ra chỗ lặp, chỗ mâu thuẫn và những gì đã lỗi thời. Không có gì thay đổi cho đến khi bạn quyết định. Với mô hình ngoài mạng của bạn, ứng dụng cho biết trước cần bao nhiêu token. Ghi chú kể lại nội dung tệp đã khóa không bao giờ được gửi đến mô hình như vậy.
- **Tệp** lưu toàn bộ bộ nhớ thành một tệp Markdown và nạp lại một tệp như vậy. Khi nạp, trước hết bạn thấy những gì sẽ được thêm, mỗi ghi chú đến tận chữ cuối; hãy đánh dấu những ghi chú muốn lấy. Ghi chú đã có ở đây không bị lặp lại.
- **Dự án khác.** Ghi chú của dự án có thư mục đã được đổi tên, chuyển đi hoặc xóa chờ trong một thẻ riêng; hãy chuyển từng ghi chú hoặc tất cả cùng lúc sang dự án đang mở.

Chỉ quy tắc giữ ghi chú mới đi vào lời nhắc hệ thống. Tác nhân nhận danh sách tiêu đề cùng tin nhắn đầu tiên của bạn và cùng các tin nhắn sau khi danh sách thay đổi. Trước đây các tiêu đề nằm trong lời nhắc hệ thống, nên mỗi ghi chú mới lại buộc máy chủ đọc lại toàn bộ ngữ cảnh; có thể bật lại cách cũ trong **Cài đặt → Tác nhân** (“Tiêu đề ghi chú trong lời nhắc hệ thống”). Tác nhân tự yêu cầu nội dung ghi chú. Khi bật “Đính kèm ghi chú vào tin nhắn”, các ghi chú có từ tương đồng với tin nhắn sẽ được đính kèm tự động. Tác nhân thấy thời hạn của ghi chú, ngày của nó và tên dự án nơi nó được viết, nhưng không thấy đường dẫn hay cuộc trò chuyện nào khác. Mặc định, tác nhân tự lưu ghi chú mà không cần hỏi; có thể bật yêu cầu phê duyệt trong **Cài đặt → Tác nhân**.

**Kỹ năng** (**Cài đặt → Kỹ năng**). Kỹ năng là thư mục chứa `SKILL.md` (frontmatter gồm `name`, `description`, tùy chọn `disable-model-invocation`). Cài đặt bằng nút “Từ thư mục…”, “Từ tệp ZIP…” hoặc qua liên kết GitHub: tới kho lưu trữ (`https://github.com/owner/repo`), tới thư mục bên trong (`…/tree/main/skills/name`) hoặc tới chính tệp `SKILL.md`. Ứng dụng chỉ tải các thư mục kỹ năng: nếu có sẵn Git, ứng dụng dùng bản sao `--depth 1 --filter=blob:none --sparse` cùng `sparse-checkout` cho các thư mục cần thiết (lấy danh sách từ cây kho lưu trữ mà không tải tệp); nếu không có Git, ứng dụng đọc cây qua API GitHub và chỉ tải các tệp kỹ năng. Nếu nguồn có nhiều kỹ năng, tất cả kỹ năng hợp lệ sẽ được cài, các mục không hợp lệ được liệt kê là đã bỏ qua. Tên trùng sẽ không bị ghi đè nếu không bấm nút “Thay thế”. Không có gì trong kỹ năng được thực thi: tệp chỉ được sao chép, tệp nén được kiểm tra để tránh giải nén ra ngoài thư mục đích, đồng thời có giới hạn về dung lượng và số lượng tệp.

Kỹ năng được cài vào thư mục chính `~/.agent_sim/skills`. Trong mục “Nâng cao: nơi cài đặt”, bạn có thể chọn **thư mục thử nghiệm** (`skills-test` trong thư mục dữ liệu ứng dụng), thư mục bộ máy `agent_sim/skills` hoặc **thư mục riêng** (nút “Chọn thư mục”). Khi chọn thư mục thử nghiệm hoặc thư mục riêng, bộ máy sẽ gắn thêm thư mục đó làm thư mục kỹ năng bổ sung: bạn có thể kiểm tra kỹ năng trong cuộc trò chuyện rồi chuyển sang thư mục chính để cài vào đó. Danh sách hiển thị nguồn của từng kỹ năng; kỹ năng trùng tên với một kỹ năng ở thư mục ưu tiên cao hơn (chính > thử nghiệm > bộ máy) được đánh dấu “đã ẩn”. Mỗi kỹ năng đều có thể xem `SKILL.md`, mở thư mục và xóa (bằng cách nhấp đúp; kỹ năng trong thư mục bộ máy không xóa được từ giao diện). Bộ máy đọc kỹ năng khi khởi động, nên thay đổi có hiệu lực từ tin nhắn tiếp theo.

**Hai loại bộ nhớ của tác nhân.** Sổ ghi chú dành cho những ghi nhớ đúng trên mọi dự án: bạn là ai, sở thích và môi trường của bạn, cách công cụ hoạt động, nơi tìm mọi thứ, và các bài học kèm nguyên nhân. Kết quả gọi công cụ, nhật ký, phiên bản và lỗi đơn lẻ không được ghi vào đây vì chúng nhanh lỗi thời và một lỗi gặp một lần có thể không lặp lại. Mọi thứ chỉ liên quan đến một dự án được tác nhân lưu trong tệp ghi chú dự án `AGENTS.md` (hoặc tệp `Agent.md`, `CLAUDE.md` đã có sẵn): cấu trúc dự án, cách biên dịch và kiểm thử, ngữ cảnh nhiệm vụ hiện tại, các mẹo và bẫy đã phát hiện. Nếu tệp tồn tại, tác nhân được hướng dẫn đọc trước khi làm việc; nếu chưa có, tạo tệp khi có thông tin cần lưu. Có thể tắt bằng công tắc “Ghi chú về dự án trong tệp AGENTS.md” trong **Cài đặt → Tác nhân**. Lời nhắc chỉ ghi nhận việc tệp có tồn tại hay không, nên sửa tệp không làm mất bộ đệm lời nhắc.

**Mỗi dự án có một sổ ghi chú riêng** (bật “Ghi chú về dự án (ứng dụng lưu giữ)” trong **Cài đặt → Tác nhân**). Ngoài sổ dùng chung, tác nhân còn giữ một sổ cho dự án đang làm. Đây là nơi ghi lại những gì đã tìm hiểu về mã và nhiệm vụ, các quyết định kèm lý do, vị trí của tài liệu cần dùng, việc đã làm và việc còn lại. Ghi chú được giữ lại khi thu gọn ngữ cảnh và trong các cuộc trò chuyện sau của cùng dự án. Cuộc trò chuyện trong một cây làm việc dùng sổ của dự án tương ứng. `AGENTS.md` vẫn là cuốn hướng dẫn ngắn nằm trong dự án, còn sổ ghi chú được lưu trong thư mục dữ liệu của ứng dụng nên không thêm tệp vào dự án. Khi bật cả hai sổ, các công cụ ghi chú nhận tham số `scope` (`project` hoặc `global`), chức năng tìm kiếm tra cả hai sổ và tiêu đề ghi chú của cả hai được gửi kèm tin nhắn của bạn. Trang “Bộ nhớ” có một thẻ cho mỗi sổ.

**Hướng dẫn dự án** là tệp `AGENTS.md` (cũng có thể là `Agent.md`, `CLAUDE.md`) chứa quy tắc của dự án: cách biên dịch, phong cách viết mã, những gì không được đụng vào. Trong cửa sổ này, bạn có thể đọc, tạo, tự viết hoặc giao cho tác nhân viết. Bật đưa vào ngữ cảnh bằng công tắc trong cửa sổ đó hoặc trong **Cài đặt → Tác nhân**. Nội dung tệp được đưa vào lời nhắc hệ thống đúng như lúc cuộc trò chuyện bắt đầu. Nếu sau đó tệp thay đổi, tác nhân nhận phần thay đổi cùng tin nhắn tiếp theo của bạn, và máy chủ giữ nguyên bộ nhớ đệm của cuộc trò chuyện.

## Ngôn ngữ, phím tắt và tốc độ khung hình

Giao diện đã được dịch sang 15 ngôn ngữ: tiếng Anh, tiếng Nga, tiếng Ukraina, tiếng Ba Lan, tiếng Đức, tiếng Pháp, tiếng Tây Ban Nha, tiếng Bồ Đào Nha, tiếng Trung, tiếng Hàn, tiếng Việt, tiếng Hindi, tiếng Bengal, tiếng Ả Rập và tiếng Urdu. Với tiếng Ả Rập và tiếng Urdu, cả cửa sổ được bố trí từ phải sang trái; mã nguồn, bảng điều khiển, phần khác biệt, đường dẫn và các khối của sơ đồ vẫn từ trái sang phải, còn mỗi tin nhắn theo hướng của ngôn ngữ của nó. Các bản dịch nằm trong [sim_gui/frontend/locales](../sim_gui/frontend/locales); `en.json` là bản nguồn. Để thêm ngôn ngữ mới, hãy sao chép `en.json`, đặt tên theo mã ngôn ngữ (ví dụ `pt-BR.json`), dịch các giá trị và ghi tên ngôn ngữ vào trường `languageName`. Sau khi khởi động lại, ngôn ngữ sẽ xuất hiện trong phần cài đặt. Khóa còn thiếu sẽ lấy từ từ điển tiếng Anh. Dạng số nhiều là đối tượng chứa các khóa của ngôn ngữ (`one`, `few`, `many`, `other`, riêng tiếng Ả Rập có thêm `zero` và `two`). Mục `errors` dịch các thông báo của Python.

Công cụ hỗ trợ dịch [scripts/locales.py](../scripts/locales.py):

- `python scripts/locales.py check` — kiểm tra mọi ngôn ngữ đều có đủ các chuỗi trong `en.json`, giữ đúng các biến thay thế `{...}` và đủ dạng số nhiều cần thiết (bài kiểm thử cũng kiểm tra như vậy);
- `python scripts/locales.py missing <folder>` — xuất mỗi ngôn ngữ một tệp chứa các chuỗi chưa dịch (bằng tiếng Anh) để dịch riêng;
- `python scripts/locales.py merge <folder>` — ghép lại các tệp đã dịch, các khóa tự sắp xếp theo thứ tự của `en.json`.

Thẻ phê duyệt và các nội dung khác do lõi tạo (câu hỏi, thông báo và nội dung bảng điều khiển) dùng ngôn ngữ giao diện. Thẻ hiển thị thông tin của lệnh gọi, gồm công cụ, tham số của công cụ và phần khác biệt của tệp. Chú giải phím của lõi được hiển thị dưới dạng gợi ý trên các nút. Văn bản viết từ phải sang trái (tiếng Ả Rập, tiếng Urdu) trong tin nhắn và ô nhập hiển thị đúng với mọi ngôn ngữ giao diện; bản thân giao diện cho tiếng Ả Rập và tiếng Urdu hiện chưa lật ngược đối xứng.

Đổi phím tắt trong **Cài đặt → Phím tắt**. Mặc định:

- `Enter` — gửi tin nhắn hoặc nội dung làm rõ cho nhiệm vụ hiện tại.
- `Shift+Enter` — xuống dòng mới.
- `Ctrl+N` — tạo phiên mới trong không gian làm việc hiện tại.
- `Ctrl+K` — tìm kiếm theo các phiên và nội dung bên trong.
- `Ctrl+B` — ẩn/hiện thanh bên.
- `Ctrl+,` — mở cài đặt.
- `Ctrl+Shift+E` — mở bảng dự án.
- `Ctrl+P` — dừng lượt hiện tại.
- `Escape` — đóng menu hoặc hộp thoại, bỏ chọn cuộc trò chuyện.
- `Ctrl+Shift+P` — mở bảng lệnh.
- `F1` — bảng tra cứu phím tắt.
- `Ctrl+F` trong cửa sổ cài đặt — tìm kiếm cài đặt.
- `Alt+↑` / `Alt+↓` — tới tin nhắn trước và sau trong cuộc trò chuyện.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` — chuyển thẻ tiếp theo và trước đó phía trên cuộc trò chuyện.
- ``Ctrl+` `` — chuyển đổi giữa cuộc trò chuyện và bảng điều khiển của nó, kể cả trong cuộc trò chuyện mới.
- `↑` / `↓` khi ô nhập trống — xem lại các tin nhắn cũ trong cuộc trò chuyện.
- `1`–`9` — chọn phương án trả lời câu hỏi của tác nhân (khi con trỏ không ở trong ô nhập).
- `Ctrl+click`, `Shift+click` trên danh sách cuộc trò chuyện — chọn nhiều cuộc cùng lúc.

Tần số làm mới luồng phát trực tiếp (5–60 khung hình/giây) nằm trong **Cài đặt → Giao diện**.

Gõ `/` để hiện lệnh `/goal` của ứng dụng (xem “Mục tiêu”) và các lệnh của bộ máy gốc: `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session`, `/subagents`. Để chạy lệnh khi có lượt đang chạy, cần dừng lượt đó trước; văn bản thông thường sẽ được gửi như phần làm rõ nhiệm vụ.

**Lệnh của riêng bạn** (**Cài đặt → Lệnh**). Một lệnh gồm tên và văn bản có các chỗ điền cho những gì bạn gõ sau tên: `{{args}}` là toàn bộ, `{{1}}` và `{{2}}` là từng từ (dấu ngoặc kép giữ nhiều từ đi cùng nhau), `{{2|main}}` cho giá trị mặc định, còn `{{project}}`, `{{file}}`, `{{date}}` là thư mục của cuộc trò chuyện, tệp đang mở và ngày hôm nay. Lệnh gửi văn bản của nó vào cuộc trò chuyện, đặt vào ô nhập để bạn viết tiếp, bắt đầu một cuộc trò chuyện mới với nó, hoặc để tác nhân giao nó cho một tác nhân phụ. Cuộc trò chuyện hiển thị dòng đúng như bạn đã gõ. Lệnh của bạn được ưu tiên hơn kỹ năng trùng tên và có thể gửi trong khi tác nhân đang làm việc.

## Trợ năng

**Cài đặt → Trợ năng** hoạt động trên mọi giao diện màu, sáng hoặc tối. Thay đổi hiện ngay và nút **Lưu** giữ lại.

- **Kích thước và chữ.** Tỷ lệ giao diện, cỡ chữ, giãn dòng và ba phông đi kèm ứng dụng: Atkinson Hyperlegible cho người thị lực kém, Andika với chữ đơn giản cho người đang học đọc và OpenDyslexic cho người mắc chứng khó đọc. Nếu phông thiếu chữ của ngôn ngữ bạn dùng, trang sẽ cho biết.
- **Độ tương phản cao.** Đen trên trắng hoặc trắng trên đen, chữ ít nhất 7:1. Tự bật khi hệ thống yêu cầu.
- **Màu cho người mù màu.** Xanh dương thay cho xanh lá và cam thay cho đỏ, bên cạnh luôn có ký hiệu.
- **Không có hiệu ứng động.** Không gì xoay hay nhấp nháy, GIF chỉ hiện khung hình đầu. Tự bật khi hệ thống yêu cầu.
- **Âm thanh.** Một âm khi cần bạn trả lời, một âm khác khi tác nhân đã xong, cả khi cửa sổ đang mở.
- **Chế độ thuận tay trái.** Một công tắc đặt thanh bên sang phải, còn bảng dự án, dấu đóng của thẻ và cuộc trò chuyện thứ hai sang trái. Có thể chọn riêng từng phần.
- **Phím cho một tay.** Phím thứ hai cho các thao tác chính dưới tay trái hoặc tay phải; các phím thông thường vẫn hoạt động. `F1` liệt kê chúng.
- **Bàn phím và trình đọc màn hình.** Phím mũi tên đi qua menu, thẻ và danh sách, `Esc` trả lại tiêu điểm, `Delete` đóng thẻ phía trên cuộc trò chuyện, và một dòng ẩn cho biết khi tác nhân làm việc, cần câu trả lời, đã xong hoặc gặp lỗi.

Những gì đã kiểm tra và những gì chưa hoạt động, bằng tiếng Anh: [docs/ACCESSIBILITY.en.md](ACCESSIBILITY.en.md).

## Cửa sổ ứng dụng và kết xuất giao diện

Giao diện mở trong cửa sổ ứng dụng Chrome (không có thanh thẻ hay thanh địa chỉ), hoặc nếu không có Chrome thì dùng Edge có sẵn trên Windows. Có thể chọn thủ công bằng cờ `--browser chrome` hoặc `--browser edge`. Chrome được ưu tiên trước vì Edge tự thêm các thành phần lên trên trang như nút Copilot khi gõ, menu khi bôi đen và gợi ý dịch. Trong hồ sơ riêng của ứng dụng, các tính năng này đã được tắt, nhưng sau các bản cập nhật Edge chúng có thể bật lại. Trình duyệt thông thường và cài đặt của bạn không bị ảnh hưởng. Python vẫn làm backend: tiến trình tác nhân, tệp, cài đặt và khóa hoạt động như trước. Trang kết nối với Python qua một WebSocket cục bộ trên `127.0.0.1`, được bảo vệ bằng mã token dùng một lần và kiểm tra origin. Ứng dụng sẽ thoát khi đóng cửa sổ, trừ khi bật “Tiếp tục chạy khi đóng cửa sổ” (**Cài đặt → Biểu tượng khay**). Nếu vẫn còn tác nhân đang chạy, cửa sổ sẽ hỏi xác nhận.

Lý do chọn cách này là Qt WebEngine không thể vừa nhanh vừa an toàn:

| Cửa sổ 2546×1318 (màn hình 4K, 150 %) | Từ lúc nhấp đến khi hiện: cài đặt | Bảng | Cuộn | Bộ nhớ video |
| --- | --- | --- | --- | --- |
| Qt, kết xuất phần mềm | 709 ms | 230 ms | giật | 0 MB |
| Qt, GPU (D3D11 hoặc Vulkan) | 70 ms | 58 ms | mượt | **rò rỉ 12,7–25 MB mỗi khung hình** |
| Edge | dưới 16 ms | dưới 16 ms | 144 khung hình/giây, p95 7,3 ms | 290 MB, ổn định |

Lỗi rò rỉ tái hiện được trên `QWebEngineView` trống trong Qt 6.10.3 và 6.12.0 cũng như qua QML `WebEngineView`, tức là nằm ngay trong Qt WebEngine. Trong 24 giây hoạt ảnh, lỗi này chiếm tới 15 GB. Trong Edge, sau 30 giây phát trực tiếp và cuộn liên tục, bộ nhớ video chỉ tăng 5 MB.

**Cài đặt → Giao diện → Tăng tốc phần cứng** tắt GPU nếu mô hình cục bộ cần bộ nhớ; giao diện khi đó sẽ chậm hơn.

Phương án dự phòng là cửa sổ Qt tích hợp dùng kết xuất phần mềm. Nó tự bật khi không có Edge và Chrome, hoặc khi dùng cờ `--qt-window`. `tests/qt_vram_runner.py --backend auto` kiểm tra xem lỗi rò rỉ đã được sửa trong phiên bản Qt mới chưa; biến `AGENT_SIM_GPU=1` bật GPU trong cửa sổ này chỉ cho phép kiểm tra đó.

Các cải thiện tốc độ khác: biểu tượng xoay được tạo hoạt ảnh theo từng bước, luồng phát chỉ truyền phần thay đổi, Markdown chỉ dựng lại phần đuôi chưa xong của câu trả lời, việc ghi SQLite được tách khỏi luồng Qt, và các dòng của nhóm công cụ thu gọn chỉ được dựng khi mở lần đầu.

## Biểu tượng khay và biểu tượng tùy chỉnh

**Cài đặt → Biểu tượng khay.** Biểu tượng Workroom Agent cạnh đồng hồ hệ thống (mặc định bật). Nhấp để hiện cửa sổ. Trong menu có: “Hiện Workroom Agent”, cuộc trò chuyện mới, cài đặt, trạng thái hiện tại của các tác nhân (đang làm việc, chờ trả lời, lệnh chạy nền), các mục tùy chỉnh và “Thoát Workroom Agent”; nếu tác nhân đang làm việc, việc đóng sẽ hỏi xác nhận.

- **Tiếp tục chạy khi đóng cửa sổ** (tắt). Đóng cửa sổ rồi thì các tác nhân và nhiệm vụ theo lịch vẫn chạy tiếp, mở lại cửa sổ từ biểu tượng khay. Câu trả lời hoàn tất và câu hỏi gửi thông báo từ khay hệ thống.
- **Mục menu riêng**: gồm tên và hành động — mở cuộc trò chuyện mới có sẵn văn bản trong ô nhập, chạy nhiệm vụ theo lịch, mở liên kết (http/https) hoặc thư mục, mở một thẻ cài đặt, mở một cuộc trò chuyện. Lệnh dành cho cửa sổ đang đóng sẽ chạy khi cửa sổ mở lại.
- **Mở ứng dụng lần thứ hai** sẽ không tạo bản sao thứ hai mà hiển thị lại cửa sổ đang chạy.

**Cài đặt → Biểu tượng.** Bất kỳ biểu tượng nào của giao diện đều có thể thay bằng tệp SVG riêng — ở thanh bên, dưới ô nhập, trong menu, tin nhắn và cài đặt. **Logo ứng dụng** trở thành biểu tượng của cửa sổ, thanh tác vụ, khay hệ thống và thẻ, đồng thời thay thế biểu tượng “tia sáng” bên trong ứng dụng. Từ tệp chỉ lấy các hình khối (tối đa 64 KB): tập lệnh, kiểu dáng, liên kết ngoài và trình xử lý sự kiện bị loại bỏ. Màu sắc của tệp được giữ nguyên; biểu tượng không có màu sẽ lấy màu chữ. “Khôi phục biểu tượng chuẩn” và “Khôi phục tất cả biểu tượng chuẩn” hủy việc thay thế.

## Cài đặt và dữ liệu

Cài đặt giao diện được lưu tách biệt với CLI. Trên Windows, có thể mở thư mục dữ liệu qua **Cài đặt → Giới thiệu → Mở thư mục dữ liệu**. Mặc định dùng `AppLocalDataLocation` của Qt — thường là `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # cài đặt và khóa được bảo vệ của GUI
├── agent-sim.log           # đầu ra của ứng dụng khi chạy không bảng điều khiển (bản trước: agent-sim.old.log)
├── agent-sim.ico           # biểu tượng lối tắt từ mục “Giới thiệu”
├── sessions.sqlite3        # lịch sử, khối câu trả lời, bản nháp, siêu dữ liệu
├── interface-profile-*/    # hồ sơ cửa sổ riêng: kích thước và vị trí
├── notebook.sqlite3        # sổ ghi chú chung của tác nhân
├── projects/               # sổ ghi chú của tác nhân cho từng dự án (<id>/notebook.sqlite3)
├── tool_catalog.json       # bộ đệm danh sách công cụ
├── programs/               # chương trình bảo mật: programs.json, và nhật ký, phát hiện, bằng chứng của từng chương trình
└── runtime/
    └── <session-id>/
        ├── project.txt     # đường dẫn runtime riêng của dự án
        ├── memory.json     # ảnh chụp bộ nhớ của bộ máy gốc
        ├── owned-mcp.json  # các máy chủ MCP do tác nhân tạo trong phiên này
        ├── research-notes.json # kết quả nghiên cứu kèm trích dẫn
        ├── outputs/        # kết quả đầy đủ của công cụ và hình ảnh
        └── core/           # nhật ký công cụ, kế hoạch và bản sao lưu
```

Khóa API mới nhập vào GUI trên Windows được mã hóa bằng Windows DPAPI cho người dùng hiện tại. Khóa không được trả về JavaScript hay đưa vào bản xuất phiên. Có thể để trống ô này: khi đó khóa nhập trước đó vẫn được giữ, hoặc bộ máy tự dùng `config.ini` / biến môi trường của nó. Lịch sử hội thoại và kết quả công cụ được lưu cục bộ dưới dạng văn bản thuần.

Cài đặt tác nhân được áp dụng từ lượt tiếp theo. Nếu thông số kết nối, mô hình hoặc cài đặt tác nhân thay đổi, tiến trình sẽ khởi động lại và nạp bộ nhớ đã lưu. Python được chỉ định rõ trong cài đặt được ưu tiên; nếu không, ứng dụng dùng `.venv` của GUI, rồi mới đến Python của ứng dụng.

## Cấu trúc dự án

```text
agent_sim_gui/
├── main.py                 # điểm khởi chạy ứng dụng
├── start.bat               # chạy trên Windows không bảng điều khiển (pythonw)
├── start-console.bat       # chạy kèm bảng điều khiển để xem đầu ra
├── setup.bat               # cài đặt vào môi trường riêng
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # khởi chạy, cửa sổ Qt dự phòng, biểu tượng
│   ├── web_host.py         # cửa sổ Chrome/Edge, WebSocket cục bộ và các trang
│   ├── bridge.py           # các thao tác RPC được phép, phiên, phần delta luồng phát, nhập phiên
│   ├── terminal_host.py    # bảng điều khiển cuộc trò chuyện phía ứng dụng: trang và công cụ tác nhân
│   ├── tray.py             # biểu tượng khay, menu và thông báo khi cửa sổ đóng
│   ├── screen_ask.py       # hỏi về màn hình: phím, ai xem, cuộc trò chuyện; screen_layer.py và screen_card.py vẽ phần này
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, dừng và chẩn đoán
│   │   ├── worker.py       # bộ điều hợp cho agent_sim hiện có
│   │   ├── desktop_tools.py # tạm dừng, sổ ghi chú, MCP phiên, quy tắc MCP
│   │   ├── research_tools.py # công cụ nghiên cứu: tìm kiếm, đọc trang dưới dạng văn bản và ghi chú
│   │   ├── script_guard.py # chữ viết lạ trong câu trả lời và chữ cái trông giống hệt trong lệnh gọi
│   │   ├── mcp_background.py # gọi MCP chạy nền như tác vụ nền của bộ máy
│   │   ├── turn_timeline.py # dòng thời gian của lượt: mô hình, công cụ, thời gian chờ, tác nhân phụ
│   │   ├── hunk_review.py  # duyệt sửa tệp theo từng đoạn trước khi ghi
│   │   ├── user_hooks.py   # lệnh hook trước và sau các lệnh gọi công cụ
│   │   ├── command_snapshots.py # sao lưu tệp trước lệnh bảng điều khiển (git ẩn của cuộc trò chuyện)
│   │   ├── slot_keeper.py  # bộ đệm cuộc trò chuyện trên đĩa llama.cpp khi slot đang bị dùng
│   │   ├── subagents.py    # theo dõi trình thực thi tác nhân phụ gốc
│   │   └── browser_server.py # khởi chạy trình duyệt MCP gốc với relay cục bộ
│   ├── services/
│   │   ├── settings.py     # cài đặt GUI và đọc cấu hình CLI
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, thùng rác, sao lưu hằng ngày và chuyển sự kiện thành lịch sử
│   │   ├── search.py       # tìm kiếm nội dung mọi cuộc trò chuyện và bộ lọc
│   │   ├── terminal.py     # bảng điều khiển cuộc trò chuyện: shell, hàng đợi lệnh, nhập liệu, dừng
│   │   ├── stats.py        # thống kê mọi cuộc trò chuyện: ngày, mô hình, lượt dài
│   │   ├── voice.py        # ghi âm giọng nói gửi máy chủ nhận dạng cục bộ
│   │   ├── turns.py        # tệp của lượt và hoàn tác
│   │   ├── goals.py        # /goal: lệnh, kiểm tra mục tiêu và tiếp tục
│   │   ├── icons.py        # làm sạch biểu tượng SVG tùy chỉnh và logo
│   │   ├── shortcut.py     # lối tắt Windows không bảng điều khiển
│   │   ├── export.py       # xuất cuộc trò chuyện ra Markdown và HTML
│   │   ├── notifications.py # gửi thông báo tới Telegram
│   │   ├── extensions.py   # tiện ích mở rộng: tệp khai báo, ví dụ, tài liệu
│   │   ├── cli_import.py   # khôi phục đầy đủ cuộc trò chuyện từ tệp lưu trữ dòng lệnh
│   │   ├── transfers.py    # xuất và nhập Desktop, bản kết xuất không nhật ký
│   │   ├── instructions.py # tệp hướng dẫn dự án
│   │   ├── notebook.py     # ghi chú của tác nhân: thời hạn, nguồn gốc, trước đây
│   │   ├── research.py     # dịch vụ tìm kiếm, đọc trang dưới dạng văn bản và hồ sơ nghiên cứu
│   │   ├── scripts.py      # hệ chữ nào là của người đọc và hệ chữ khác bị coi là lỗi ở đâu
│   │   ├── media.py        # nội dung đa phương tiện trong câu trả lời: loại tệp theo nội dung, vé, tệp từ web
│   │   ├── mcp.py          # cấu hình MCP và quy tắc quyền
│   │   ├── workspace.py    # đọc tệp, Git, danh sách mô hình
│   │   ├── changes.py      # ảnh chụp và phần khác biệt so với đầu phiên
│   │   ├── outputs.py      # kết quả đầy đủ, trang ngữ cảnh, hình ảnh
│   │   └── browser.py      # truy cập Python tới relay MCP cục bộ
│   └── frontend/
│       ├── index.html      # khung sườn giao diện
│       ├── styles.css      # thiết kế, chủ đề và kích thước
│       ├── app.js          # vỏ giao diện, thao tác, bảng, áp dụng phần delta
│       ├── sidebar.js      # cây không gian làm việc và cuộc trò chuyện
│       ├── controls.js     # hộp thoại và trang cài đặt
│       ├── research.js     # Cài đặt → Nghiên cứu chuyên sâu và danh sách hồ sơ trong menu “Tùy chọn”
│       ├── features.js     # công tắc với các cài đặt bên dưới, trên trang mà nó thuộc về
│       ├── experimental.js # Cài đặt → Thử nghiệm: chỉ những gì đang được thử
│       ├── media.js        # nội dung đa phương tiện trong câu trả lời và trình xem
│       ├── transcript.js   # nút tin nhắn ổn định, Markdown phát trực tiếp
│       ├── select.js       # danh sách thả xuống bên trong trang
│       ├── browser.js      # giao diện xem và điều khiển trình duyệt MCP tích hợp
│       ├── icons.js        # biểu tượng SVG tích hợp và thay bằng biểu tượng riêng
│       ├── personal.js     # trang “Biểu tượng khay” và “Biểu tượng”
│       ├── workbench.js    # danh sách nhiệm vụ, dàn ý cuộc trò chuyện, hồ sơ cài đặt
│       ├── split.js        # cuộc trò chuyện (hoặc tác nhân phụ) thứ hai cạnh bên
│       ├── terminal.js     # thẻ “Bảng điều khiển”
│       ├── chataids.js     # “Hỏi về nội dung này”, đường dẫn liên kết, phím tắt, thứ tự thẻ
│       ├── stats.js        # trang “Thống kê”
│       ├── voice.js        # nhập giọng nói: ghi âm, WAV 16 kHz
│       ├── locales/        # bản dịch
│       └── vendor/         # Marked, DOMPurify cục bộ và giấy phép của chúng
├── scripts/
│   ├── locales.py          # kiểm tra bản dịch, xuất phần chưa dịch và ghép lại
│   └── recover_chats.py    # tìm và khôi phục cuộc trò chuyện đã xóa từ bản sao cơ sở dữ liệu
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # dịch vụ, bộ máy thật, Qt và giao diện trình duyệt
```

HTML/CSS/JavaScript chỉ đảm nhận vẽ giao diện. Việc khởi chạy, tiến trình tác nhân, quyền, tệp, cài đặt, khóa và lưu trữ được thực hiện bằng Python. Không cần Node.js, npm hay dựng frontend để chạy. Cũng không cần Rust: độ trễ là do kết xuất, chứ không phải mã ứng dụng.

## Tính năng

- Câu trả lời phát trực tiếp từ `AgentModel` thật. Các chuỗi lệnh gọi và suy luận được thu gọn thành các khối nối tiếp, ngăn cách bởi văn bản thường. Công cụ có biểu tượng theo chủ đề, kết quả đầy đủ tải theo yêu cầu và hình ảnh.
- Các chế độ từ `agent_sim/models`: `agent`, `chat`, `debug`, `orchestrator` và các thư mục khác được phát hiện có `run.py`.
- Nhiều phiên đồng thời với tiến trình, quyền, bộ nhớ, tệp runtime và kết nối MCP riêng biệt.
- Tiếp tục các cuộc trò chuyện đã lưu sau khi đóng ứng dụng; tự động giải phóng các tiến trình nhàn rỗi dư thừa khỏi bộ nhớ.
- Đính kèm tệp văn bản từ dự án đã chọn: tối đa 8 tệp, mỗi tệp 500 KB và tổng cộng tối đa 700 000 ký tự mỗi tin nhắn kèm tệp.
- Chọn mô hình từ `/v1/models` hoặc nhập ID tùy ý.
- Các mức quyền `default`, `acceptEdits`, `plan`, `bypassPermissions` do bộ máy gốc thực thi. Có thể đổi chế độ trong lúc làm việc. Ở chế độ “Toàn quyền truy cập” (`bypassPermissions`), việc truy cập đường dẫn ngoài môi trường cách ly cũng không cần hỏi: bộ máy kiểm tra việc này tách biệt với chế độ, nên Desktop tự trả lời các yêu cầu đó. Nếu có thẻ đang mở và bạn chuyển chế độ, thẻ sẽ đóng lại kèm sự chấp thuận. Các quy tắc “hỏi” do bạn đặt vẫn tiếp tục hỏi.
- Dừng lượt, dừng từng công cụ riêng lẻ và làm rõ nhiệm vụ trong khi đang chạy.
- Tóm tắt thay đổi của phiên: tệp, số dòng và ký tự, phần khác biệt chi tiết. Mốc so sánh là ảnh chụp trước lượt đầu tiên. Git / HEAD khả dụng riêng biệt.
- Tác nhân phụ: bật/tắt, công cụ, MCP, yêu cầu phê duyệt, giới hạn quyền, chạy song song.
- Trình duyệt tích hợp: cùng các trang, thẻ và cookie mà tác nhân điều khiển. Bật MCP, chọn **browser** và nhấn “Bật trình duyệt” trong thẻ “Trình duyệt”.
- Danh mục kỹ năng, cài đặt RAG, suy luận, bộ nhớ, ngữ cảnh, thị giác và chạy song song công cụ.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

Các bài kiểm thử giao diện cần Google Chrome, hoặc nếu không có (như trên CI) thì dùng Chromium của Playwright: `python -m playwright install chromium`. Các trang kiểm thử gỡ bỏ chính sách bảo mật trang để thao tác chờ của Playwright hoạt động; một bài kiểm thử riêng xác minh trang thật vẫn có chính sách đó. Các bài kiểm thử tích hợp dùng `agent_sim` thật nằm kề bên và một máy chủ kiểm thử cục bộ tất định tương thích OpenAI. Chúng không gọi API thật và không tiêu tốn token của mô hình.

Các kiểm tra riêng cho cửa sổ Qt thật:

| Lệnh | Nội dung kiểm tra |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | Độ ổn định của các nút qua 200 lần cập nhật, danh sách thả xuống, menu chuột phải. |
| `tests/qt_repaint_runner.py --output <folder>` | Vẽ lại công tắc mà không cần thao tác nhập lần hai. |
| `tests/qt_artifact_runner.py --output <folder>` | Lỗi hiển thị khi nhấp nhanh: nháy trắng trên màn hình thật và điểm ảnh cũ sau khi vẽ lại toàn bộ. |
| `tests/qt_perf_runner.py --output <folder>` | Tốc độ khung hình, độ trễ luồng Qt, chuyển cuộc trò chuyện, bộ nhớ. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Độ trễ từ lúc nhấp chuột và cuộn thật đến khi xuất hiện điểm ảnh mới trong cửa sổ Qt. |
| `tests/qt_vram_runner.py --backend auto` | Rò rỉ bộ nhớ video theo khung hình trong Qt. |
| `tests/browser_latency_runner.py --output <folder>` | Độ trễ khi nhấp, độ mượt khi cuộn và bộ nhớ trong cửa sổ Edge. |
| `tests/browser_vram_runner.py --output <folder>` | Độ ổn định bộ nhớ video của Edge khi phát trực tiếp kéo dài. |

## Giới hạn hiện tại

Phần xem tệp và phần khác biệt chỉ để đọc; tác nhân là người chỉnh sửa. Chạy trên đám mây và tạo PR chưa được triển khai.

Việc hỗ trợ từng mô hình cụ thể, cơ sở dữ liệu RAG và các máy chủ MCP riêng lẻ phụ thuộc vào bộ máy đã cấu hình và tính sẵn sàng của các dịch vụ tương ứng.

Nếu công cụ bên thứ ba không phản hồi thao tác hủy, sau 6 giây ứng dụng sẽ kết thúc tiến trình phiên và các tiến trình con trên Windows. Lịch sử giao diện vẫn được giữ lại, còn bộ nhớ tác nhân được khôi phục từ lượt hoàn tất gần nhất.

Nền tảng kiểm thử chính là Windows và Python 3.13. Trên Linux, khóa API được lưu qua keyring (KWallet, GNOME Keyring); macOS chưa được kiểm thử.
