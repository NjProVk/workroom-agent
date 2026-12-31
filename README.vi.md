<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Ứng dụng máy tính cho các tác nhân AI chạy trên GPU của bạn.**

Tác nhân lập trình cho mô hình cục bộ và API đám mây, từ một cuộc trò chuyện đến sơ đồ nhiều tác nhân.<br>
Nó đọc mã của bạn, chỉnh sửa khi được bạn cho phép và chạy lệnh.<br>
Nó giữ bộ nhớ đệm prompt luôn sẵn sàng, nên cuộc trò chuyện dài vẫn nhanh trên GPU của bạn và ít tốn kém trên đám mây.

**Cấu hình có sẵn:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — hoặc bất kỳ địa chỉ OpenAI-compatible nào.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · **Tiếng Việt** · [中文](README.zh.md)

[Tải xuống](#download) · [Làm được gì](#what-it-does) · [Xem cách hoạt động](#see-it-work) · [Tất cả tính năng](#all-features) · [FAQ](#faq)

</div>

<br>

![Một tin nhắn: tác nhân lập kế hoạch, chỉnh sửa khi được phép, chạy kiểm thử và báo cáo kết quả](docs/media/hero.webp)

<sub>Một tin nhắn: kế hoạch dựa trên mã thật, danh sách việc cần làm, một chỉnh sửa được phép trong phiên, từng lệnh hiện ra trước khi chạy, kiểm thử đạt và mỗi thay đổi nằm trong một tab riêng. Video được ghi từ chính ứng dụng. Chỉ phần trả lời của mô hình được soạn sẵn để video ngắn hơn ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Làm được gì

- **Cục bộ.** Cuộc trò chuyện, cài đặt và khóa API được lưu trên ổ đĩa của bạn. Ứng dụng chỉ kết nối tới máy chủ mô hình bạn chọn (llama.cpp, Ollama, Strata hoặc bất kỳ API tương thích OpenAI nào) và các dịch vụ bạn tự bật, như thông báo. Nếu bạn chọn mô hình của riêng mình, ứng dụng cũng tải engine từ GitHub và mô hình từ Hugging Face, và chỉ sau khi bạn bấm nút ghi rõ dung lượng của chúng.
- **Nhanh trên một GPU.** Các tác nhân thường khiến máy chủ mô hình đọc lại toàn bộ cuộc trò chuyện. Workroom Agent giữ phần đầu prompt giống nhau giữa các yêu cầu: bước lập kế hoạch dùng chung phần đó, danh sách công cụ không đổi, và lịch sử giữ mỗi tin nhắn đúng như máy chủ đã đọc. llama.cpp và Strata dùng lại bộ nhớ đệm, và mỗi câu trả lời cho biết bao nhiêu token lấy từ đó.
- **99% lấy từ bộ nhớ đệm, đo trên OpenRouter.** Kiểm tra ngày 16 tháng 12 năm 2026: trong 617 triệu token đầu vào gửi đi trong một ngày, 611 triệu được lấy từ bộ nhớ đệm và chỉ 6,13 triệu phải đọc lại. Lý do cũng giống như với mô hình cục bộ: lịch sử giữ mỗi tin nhắn đúng như nhà cung cấp đã đọc, và prompt hệ thống không đổi. Ngoài ra, mỗi cuộc trò chuyện gửi cho OpenRouter một `session_id` riêng, nhờ đó cuộc trò chuyện ở lại với nhà cung cấp đang giữ bộ nhớ đệm của nó. Claude, và Qwen do Alibaba cung cấp, chỉ dùng bộ nhớ đệm khi yêu cầu đòi hỏi; ứng dụng tự thêm yêu cầu này.
- **99,4% lấy từ bộ nhớ đệm, cả trên API riêng của Anthropic.** Đo với Claude Fable 5.2 trong một giờ làm việc ngày 15 tháng 12 năm 2026: trong 32,6 triệu token đầu vào, 32,4 triệu (99,4%) được đọc từ bộ nhớ đệm, 0,2 triệu (0,6%) là phần mới và được ghi vào đó cho yêu cầu tiếp theo, chỉ 118 token (0,0004%) được đọc không qua bộ nhớ đệm. Ứng dụng đặt dấu bộ nhớ đệm của Claude ở cuối mỗi yêu cầu, nên yêu cầu sau tìm thấy ở đó mọi thứ trước nó.
- **Phê duyệt và hoàn tác.** Thao tác sửa và lệnh có thể chờ bạn phê duyệt. Bạn có thể xem thay đổi theo từng đoạn, hoàn tác cả một lượt (kể cả những gì lệnh của lượt đó đã thay đổi), hoặc tắt riêng một yêu cầu mà vẫn giữ mọi thứ bạn yêu cầu sau đó. Quy tắc cho từng công cụ cho biết điều gì được phép, điều gì phải hỏi và điều gì bị từ chối.
- **Trong cửa sổ hoặc trong terminal.** `workroom` mở cùng những cuộc trò chuyện đó trong terminal của bạn, kể cả qua SSH, còn `workroom run` làm một việc cho tập lệnh. Cuộc trò chuyện bắt đầu ở nơi này sẽ tiếp tục ở nơi kia.
- **Đã đóng là đóng hẳn.** Bạn có thể đóng tệp, thư mục và cả dự án với các mô hình AI. Mật khẩu hoặc mã thông báo có một cái tên, và mô hình chỉ thấy tên, không bao giờ thấy giá trị ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **Cả trên các máy khác của bạn, kể cả màn hình.** Một máy chủ qua SSH, một laptop sau khi đối chiếu sáu chữ số, một chiếc điện thoại: tác nhân chạy lệnh trên một máy hoặc cùng lúc trên cả nhóm và chuyển tệp. Mở màn hình của một máy tính cho nó, nó sẽ thấy màn hình ấy và dùng chuột, bàn phím ở đó, trong lúc trên màn hình ấy luôn có bảng báo với nút dừng.
- **Tùy biến.** Giao diện màu, biểu tượng, tiện ích mở rộng có thẻ và bảng riêng, cùng hook trước và sau khi gọi công cụ. Giao diện được dịch sang 15 ngôn ngữ.
- **Thông báo.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, email, Lark, Feishu, Mattermost hoặc webhook. Bạn có thể trả lời phê duyệt và câu hỏi từ ntfy, Matrix, Zulip, Telegram hoặc máy chủ của riêng bạn. Thêm một dịch vụ mới chỉ cần một tệp Python.
- **Tự động hóa.** Webhook khởi động tác nhân từ CI, cron hay bất kỳ script nào. Sơ đồ nối nhiều tác nhân thành một quy trình, ví dụ một lập trình viên và một người duyệt chạy trên mô hình khác. Webhook có thể chạy cả một sơ đồ để biến báo cáo lỗi của máy chủ thành bản sửa được duyệt, kiểm tra, đẩy lên kho mã và triển khai trong lúc bạn ngủ. Trình theo dõi báo cho bạn khi một trang, thư mục hoặc máy chủ thay đổi, và những gì bạn đã làm mẫu một lần trong trình duyệt được làm lại mà không cần mô hình. `--server` chạy mọi thứ mà không cần cửa sổ.

<a name="see-it-work"></a>
## Xem cách hoạt động

### Sẵn sàng sau nửa phút

Ở lần chạy đầu tiên, bạn chọn ngôn ngữ và giao diện, mô hình và thư mục làm việc. Với mô hình, ứng dụng đề xuất một mô hình hợp với máy của bạn, tải xuống và khởi động chỉ bằng một nút. Hoặc nó tìm thấy llama.cpp, Strata, Ollama, LM Studio, vLLM hay Jan đang chạy sẵn trên máy. Hoặc bạn dùng dịch vụ đám mây (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral và nhiều dịch vụ khác) với khóa của mình, và ứng dụng kiểm tra khóa trước khi lưu.

![Lần chạy đầu tiên: ngôn ngữ, cỡ giao diện, mô hình được chọn cho máy này, máy chủ tìm thấy trên máy và tác vụ đầu tiên](docs/media/setup.webp)

### Máy chủ mô hình do ứng dụng khởi động

Chọn engine và một thiết lập sẵn: một cuộc trò chuyện với toàn bộ ngữ cảnh, nhiều cuộc trò chuyện và tác nhân phụ, ít bộ nhớ video hoặc chỉ bộ xử lý. Ứng dụng tìm chương trình, liệt kê các mô hình đã có trên máy (mô hình của chính Strata, của Ollama, tệp GGUF từ LM Studio, Hugging Face và thư mục của bạn, mỗi mô hình kèm tệp thị giác) và viết lệnh nó sẽ chạy. Ứng dụng khởi động máy chủ, chờ đến khi máy chủ trả lời và dừng nó khi ứng dụng đóng.

![Một máy chủ mô hình: thiết lập sẵn, một mô hình trên máy này, tên của nó trong Strata, khởi động](docs/media/servers.webp)

### Mô hình của bạn và đám mây, chỉ cách nhau một lần nhấp

Lưu mỗi kết nối dưới một cái tên: mô hình trên máy của bạn, OpenRouter, Claude. Một lần nhấp chuyển ứng dụng sang kết nối khác. Hoặc bạn lấy mô hình của kết nối khác cho riêng một cuộc trò chuyện: menu cho biết trước hết nó phải đọc bao nhiêu phần của cuộc trò chuyện đó, còn các cuộc khác vẫn giữ mô hình của mình. Mỗi kết nối giữ mô hình, kích thước ngữ cảnh và tham số tạo của riêng nó, và khóa chỉ được gửi đến đúng máy chủ của nó.

![Ba kết nối đã lưu, chuyển đổi bằng một lần nhấp; sau đó một cuộc trò chuyện lấy mô hình đám mây, các cuộc khác giữ nguyên](docs/media/connections.webp)

### Dùng chung bảng điều khiển với tác nhân

Mỗi cuộc trò chuyện có shell riêng (PowerShell trên Windows, bash trên Linux), kể cả khi bạn chưa gửi tin đầu tiên. Nếu bạn tự chạy lệnh, tác nhân sẽ thấy lệnh đó cùng tin nhắn tiếp theo. Tác nhân chạy lệnh trong cùng shell và bạn có thể theo dõi ngay.

![Bạn chạy một lệnh rồi tác nhân tiếp tục trong cùng bảng điều khiển](docs/media/console.webp)

### Cùng những cuộc trò chuyện đó trong terminal của bạn

Gõ `workroom` trong thư mục của một dự án, hoặc `workroom "điều bạn muốn"`. Đây vẫn là ứng dụng đó, chỉ không có cửa sổ: cùng những cuộc trò chuyện, mô hình, công cụ, quyền và bộ nhớ. Cuộc trò chuyện bắt đầu trong terminal cũng có trong cửa sổ, và điều bạn viết ở nơi này hiện ngay ở nơi kia. Tác nhân hỏi trước khi thay đổi bất cứ điều gì, và chỉ một chữ số mới là câu trả lời: những từ bạn đang gõ lúc đó không vô tình cho phép một lệnh.

`/` mở các lệnh. Vài từ là tìm được lệnh theo việc nó làm, hoặc một cài đặt: mọi cài đặt đều ở đó, và cài đặt đổi trong terminal cũng đổi trong cửa sổ.

Qua SSH cũng vậy. Khi đường truyền đứt giữa chừng, tác nhân vẫn làm tiếp, và `workroom continue` đưa bạn trở lại với nó. `workroom serve` hiện toàn bộ cửa sổ của máy chủ trong trình duyệt của bạn, còn `workroom run "..."` làm một việc cho tập lệnh: câu trả lời đi ra stdout, và mã thoát cho biết việc kết thúc ra sao.

![Một yêu cầu gõ sau lệnh workroom; tác nhân đọc, sửa, hỏi trước khi chạy kiểm thử rồi trả lời. Sau đó là cùng cuộc trò chuyện trong cửa sổ và một tin nhắn viết ở đó hiện ra trong terminal](docs/media/terminal.webp)

### Hỏi về bất cứ thứ gì trên màn hình

Nhấn `Ctrl+Alt+S` trong bất kỳ chương trình nào. Màn hình tối đi một chút: nhấp vào một cửa sổ hoặc kéo khung quanh một phần màn hình, đặt câu hỏi, và câu trả lời hiện trên một thẻ nhỏ ngay bên cạnh. **Tiếp tục trong cuộc trò chuyện** biến nó thành một cuộc trò chuyện. Ứng dụng chỉ nhìn màn hình vào lúc đó, và trước khi ảnh được gửi đến một máy chủ lần đầu tiên, thẻ sẽ hỏi bạn.

![Một thông báo lỗi được nhấp chọn trên màn hình đã tối đi, câu hỏi gõ trên thẻ bên cạnh, câu trả lời hiện ngay tại đó, và chính cuộc trao đổi ấy được mở thành cuộc trò chuyện](docs/media/screen.webp)

### Làm việc cả trên các máy khác của bạn, kể cả màn hình

Hãy thêm một máy chủ qua SSH, hoặc chiếc laptop ở phòng bên: một lệnh trên máy đó và sáu chữ số để đối chiếu. Tác nhân chạy lệnh ở đó, trên một máy hoặc cùng lúc trên cả nhóm, và chuyển tệp theo hai chiều. Mở màn hình của thiết bị cho nó, nó sẽ thấy màn hình ấy và dùng chuột, bàn phím ở đó như nó làm được trên máy này: đọc điều chương trình báo và bấm nút mà không lệnh nào bấm được. Qua SSH cũng được: máy đó chỉ cần có Python. Hoạt động đầy đủ trên Windows và Linux dùng X11. Cho Wayland (chỉ xem, cần có `grim`) và cho Mac thì đã viết, nhưng chưa thử trên máy thật.

- **Đóng cho đến khi bạn mở**, riêng cho từng thiết bị: chỉ xem, hoặc cả điều khiển. Thẻ hỏi cho thấy ngay trên ảnh chuột sẽ bấm vào đâu, cho đến khi bạn cho phép nhiều hơn.
- **Người ngồi trước máy được ưu tiên.** Trong lúc tác nhân xem, trên màn hình đó có một bảng báo với nút dừng mọi thứ ngay lập tức; khi có người dùng chuột hoặc bàn phím, tác nhân sẽ chờ.
- **Bạn thấy điều nó thấy.** Ảnh chụp nằm ngay trong câu trả lời. Ảnh được gửi cho mô hình của cuộc trò chuyện và ở lại trong cuộc trò chuyện trên máy của bạn, không ở máy kia.

![Chương trình hóa đơn trên laptop không mở được: tác nhân xem màn hình của máy đó, dùng lệnh khởi động cơ sở dữ liệu đã dừng rồi bấm Retry ở đó](docs/media/devices.webp)

### Tác nhân vẽ những điều không thể diễn đạt bằng lời

Hãy yêu cầu các lựa chọn, tác nhân sẽ vẽ ngay trong câu trả lời bằng màu của giao diện bạn đang dùng. Tác nhân có thể vẽ bản mẫu, sơ đồ hoặc biểu đồ nhỏ, hay đặt các phương án cạnh nhau. Một nút trong hình chèn lựa chọn của bạn vào ô nhập tin nhắn để bạn gửi. Hình chạy trong môi trường cách ly, không thể truy cập ứng dụng hay Internet. Bạn có thể xem mã bằng một cú nhấp.

![Hai bố cục của một bảng được vẽ trong câu trả lời. Nhấp vào một bố cục sẽ đưa lựa chọn đó vào ô nhập tin nhắn](docs/media/visuals.webp)

### Chỉ vào chỗ cần sửa

Mở trang web của bạn trong trình duyệt của tác nhân, nhấn **Chỉ chỗ** rồi nhấp vào những gì bạn muốn khác đi: một nút, một tiêu đề, một khoảng trống. Ở mỗi chỗ, hãy viết cần sửa gì, trên một trang hoặc nhiều trang, rồi gửi tất cả trong một tin nhắn. Tác nhân biết mỗi chỗ là phần tử nào và kiểu dáng của nó được viết ở đâu. Dưới câu trả lời, bạn thấy từng chỗ trước và sau khi sửa, và một nút đưa tất cả về như cũ.

![Hai chỗ trên một trang được chỉ ra kèm vài chữ cho mỗi chỗ; tác nhân sửa mã, và mỗi chỗ hiện trước và sau khi sửa](docs/media/point.webp)

### Làm mẫu một lần, sau đó ứng dụng tự làm

Nhấn **Ghi lại** trong trình duyệt của tác nhân và làm một việc như bạn vẫn làm: đăng nhập, chọn tháng, tải hóa đơn. Ứng dụng ghi lại thành các bước bằng lời dễ hiểu, bỏ những cú nhấp nhầm và lấy mật khẩu từ “Bí mật” thay vì ghi lại. Từ đó ứng dụng tự làm, không cần mô hình: bằng một nút, theo lịch hoặc khi một trình theo dõi báo. Trước bước thanh toán, gửi hoặc xóa, và khi trang web đã thay đổi, ứng dụng sẽ hỏi.

![Một lần tải tệp trên trang web được ghi lại, các bước của nó bằng lời, rồi ứng dụng tự làm lại và hóa đơn nằm trong dự án](docs/media/actions.webp)

### Nghiên cứu cho bạn xem kế hoạch trước

Bật chế độ nghiên cứu và hỏi một câu cần nguồn. Trước khi tìm kiếm, tác nhân đưa ra kế hoạch: nó hiểu câu hỏi thế nào, sẽ làm rõ những gì và sẽ tìm ở đâu. Bạn có thể bắt đầu, chọn độ sâu khác hoặc viết điều cần thay đổi. Sau đó nó gửi nhiều truy vấn cùng lúc tới các dịch vụ tích hợp, tới SearXNG của riêng bạn hoặc một API trả phí, đọc các trang dưới dạng văn bản, ghi lại phát hiện kèm trích dẫn mà ứng dụng đối chiếu với trang, rồi trả lời kèm các trang đã đọc.

![Một câu hỏi, kế hoạch nghiên cứu, nhiều truy vấn cùng lúc, các trang đã đọc và câu trả lời kèm nguồn](docs/media/research.webp)

### Những gì tác nhân nhớ, bạn đều xem được

Các ghi chú của tác nhân là một trang bạn có thể đọc và sửa. Mỗi ghi chú cho biết nó đến từ đâu, có hiệu lực bao lâu và đã giúp ích bao nhiêu lần. Những gì lỗi thời chuyển vào “Trước đây”, còn hai ghi chú mâu thuẫn được đặt cạnh nhau để bạn chọn. Dưới câu trả lời, một dòng thu gọn nêu những ghi chú mà câu trả lời thực sự dựa vào.

![Một câu trả lời với dòng nêu hai ghi chú mà nó dựa vào, rồi trang “Bộ nhớ”: hai ghi chú mâu thuẫn, một trong hai được chọn, và những ghi chú lỗi thời nằm trong “Trước đây”](docs/media/memory.webp)

### Mỗi tác nhân phụ có một tab riêng

Giao từng phần của tác vụ cho các tác nhân phụ. Mỗi tác nhân phụ có một cuộc trò chuyện trong tab riêng. Bạn có thể xem tác nhân phụ đọc và suy luận trong lúc tác nhân chính chờ, hoặc để nó chạy nền. Tác nhân chính tập hợp kết quả. Khi bật các slot của llama.cpp, tác nhân phụ dùng một slot trống hoặc bộ nhớ đệm của cuộc trò chuyện được lưu tạm trên ổ đĩa máy chủ để không phải đọc lại sau đó.

Nếu gặp vướng mắc, tác nhân phụ hỏi tác nhân chính trước. Tác nhân chính dựa vào cuộc trò chuyện để trả lời. Chỉ những câu hỏi chưa giải quyết được mới chuyển đến bạn. Tác nhân phụ cũng có thể chạy mô hình từ **Cài đặt → Mô hình khác**, trên máy chủ khác hoặc với nhà cung cấp khác, trong tab riêng như các tác nhân còn lại.

![Hai tác nhân làm nhiệm vụ kiểm tra: một hỏi tác nhân chính và nhận câu trả lời, một chạy trên mô hình của nhà cung cấp khác](docs/media/agents.webp)

### Các cuộc trò chuyện nhắn cho nhau

Hai dự án dùng chung một máy tính, và một cuộc trò chuyện sắp cản trở cuộc kia. Hãy nói với nó: “nhờ cuộc trò chuyện của trò chơi đừng bắt đầu bản dựng mới, tôi đang cập nhật driver đồ họa”. Nó nhắn cho tác nhân bên kia và cho bạn xem câu trả lời. Lời nhờ nằm ở cả hai cuộc trò chuyện cho đến khi bạn nhấn **Xong rồi**, kể cả sau khi khởi động lại máy tính. Nếu bạn vẫn nhờ cuộc trò chuyện đang chờ tạo bản dựng, nó nhắc bạn trước; khi driver đã xong, nó tự tiếp tục. Với cuộc trò chuyện kia, đây là lời nhờ của một tác nhân, không bao giờ là sự cho phép của bạn, và bạn được hỏi trước tin nhắn đầu tiên.

![Một cuộc trò chuyện nhờ cuộc khác đừng bắt đầu bản dựng trong lúc cập nhật driver đồ họa: câu trả lời, lời nhắc và bản dựng tự bắt đầu sau “Xong rồi”](docs/media/chats.webp)

### Sơ đồ: tự vẽ nhóm tác nhân

Vẽ các khối để lập kế hoạch, viết mã và kiểm tra. Mỗi khối có prompt hệ thống, công cụ (tất cả, chỉ đọc, được chọn hoặc không có), MCP và tác nhân phụ riêng. Trong cài đặt nâng cao của khối, bạn chọn mô hình và nhà cung cấp, mức suy luận, nhiệt độ và các tham số khác, máy chủ và công cụ MCP, cùng số tác nhân phụ được phép sử dụng. Nối các khối và mô tả khi nào công việc đi theo từng đường, chẳng hạn “kiểm thử thất bại” hoặc “bố cục đã thay đổi”. Khối đọc điều kiện và chọn đường đi. Bạn cũng có thể dùng mẫu có sẵn: luôn, khi chắc chắn, khi không chắc hoặc khi nhắc đến một nội dung. Khối chính đối chiếu kết quả với tiêu chí hoàn tất và gửi lại để làm tiếp cho tới khi đạt. Khối nhận việc có thể tiếp tục cuộc trò chuyện hoặc bắt đầu lại. Thẻ “Đích” đặt tiêu chí hoàn tất, các kiểm tra thực hiện trước và hành động tiếp theo: thông báo, tạo commit, đẩy thay đổi hoặc triển khai. Nếu kiểm tra như chạy kiểm thử thất bại, đầu ra được gửi lại khối bạn chọn.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Sơ đồ có điều kiện liên kết viết bằng lời của bạn, khối kiểm tra dùng mô hình riêng và lần chạy hoàn tất sau một lần gửi lại](docs/media/schemes.webp)

### Mỗi tác nhân chỉ có quyền và công cụ cần thiết

Trong một sơ đồ, mỗi khối có công cụ, máy chủ MCP, mô hình và quyền riêng. Ở đây, tác nhân nghiên cứu có thể truy cập Internet qua máy chủ network. Trong số các công cụ của máy chủ đó, tác nhân chỉ được dùng `http_request` để đọc tài liệu hiện hành của dịch vụ. Tác nhân viết mã không có quyền truy cập Internet hay MCP, chỉ có các công cụ xử lý tệp được cấp. Khi cần thông tin từ web, tác nhân viết mã hỏi tác nhân nghiên cứu, rồi tác nhân nghiên cứu tra cứu và trả lời. Tương tự, bạn có thể chỉ cấp quyền gửi dữ liệu ra ngoài cho khối có nhiệm vụ kiểm tra xem việc gửi có an toàn hay không.

![Tác nhân nghiên cứu có Internet, tác nhân viết mã thì không. Tác nhân viết mã đặt câu hỏi, tác nhân nghiên cứu đọc tài liệu hiện hành và trả lời](docs/media/access.webp)

<sub>Trang tài liệu trong video được phục vụ từ máy tính này. Yêu cầu lấy trang đi qua máy chủ network đi kèm ứng dụng.</sub>

### Webhook: gọi tác nhân khi cần

Mỗi webhook có địa chỉ, mã thông báo, thư mục và chỉ dẫn riêng. Gửi tin nhắn và tệp qua `curl`, CI hoặc trình xử lý lỗi của tập lệnh để tác nhân bắt đầu làm việc. Sau khi hoàn tất, ứng dụng có thể tạo commit và đẩy thay đổi, chạy lệnh và báo qua điện thoại. Yêu cầu cấp quyền khi chạy được gửi đến các kênh hai chiều. Trên máy chủ, `main.py --server` chạy mà không mở cửa sổ. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Tác vụ chạy ban đêm thất bại và gọi webhook. Tác nhân sửa mã và hỏi qua ntfy trên điện thoại trước khi chỉnh sửa và đẩy thay đổi](docs/media/automation.webp)

<sub>Hình điện thoại được chèn lên video. Nó hiển thị nội dung ứng dụng đã gửi đến máy chủ ntfy cục bộ. Các nút trả lời thông qua máy chủ đó, giống như trong ứng dụng ntfy.</sub>

### Máy chủ tự sửa lỗi: webhook chạy một sơ đồ

Webhook có thể khởi động một sơ đồ thay cho một tác nhân đơn lẻ. Lúc 3 giờ sáng, bộ phân tích cú pháp trên máy chủ của bạn gặp lỗi và trình xử lý lỗi gửi nhật ký đến webhook. Sơ đồ tiếp nhận công việc trong thư mục riêng. Tác nhân phụ trách sửa lỗi tìm nguyên nhân trong nhật ký và sửa mã. Khối chính duyệt bản sửa, sau đó bộ phân tích cú pháp được chạy để kiểm tra. Nếu kiểm tra thất bại, công việc được chuyển lại cho tác nhân phụ trách sửa lỗi cùng với đầu ra của lần chạy. Sau đó sơ đồ đẩy bản sửa lên kho mã, triển khai lại bộ phân tích cú pháp trên máy chủ và báo qua điện thoại của bạn lỗi gì đã xảy ra và sơ đồ đã xử lý ra sao. Không ai phải thức. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![Bộ phân tích cú pháp trên máy chủ gặp lỗi và gửi nhật ký. Sơ đồ sửa mã, duyệt bản sửa, chạy bộ phân tích cú pháp, đẩy thay đổi lên kho mã, triển khai và báo qua điện thoại](docs/media/oncall.webp)

<sub>Hình thiết bị đầu cuối của máy chủ và hình điện thoại được chèn lên video. Chúng hiển thị đầu ra thực tế của bộ phân tích cú pháp trước và sau khi sửa, cùng nội dung ứng dụng đã gửi đến máy chủ ntfy cục bộ.</sub>

### Ứng dụng để mắt đến mọi thứ giúp bạn

Đưa cho ứng dụng một trang, một nguồn tin, một thư mục, một máy chủ hoặc một lệnh để xem, và nói khi nào thì đáng chú ý: giá xuống dưới một mức, có thứ mới xuất hiện, máy chủ im lặng. Mã đơn giản xem và so sánh; mô hình chỉ được hỏi ở nơi bạn muốn. Khi điều đó xảy ra, ứng dụng báo cho bạn, ngay trên máy hoặc trên điện thoại, và tác nhân có thể đã chuẩn bị sẵn bước tiếp theo. Mỗi trình theo dõi đều giữ nhật ký. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![Một trình theo dõi giá trên một trang, giá xuống dưới mức đã đặt và bản nháp của tác nhân đã sẵn sàng](docs/media/watchers.webp)

### Học một điều mới

Hãy viết điều bạn muốn học, ví dụ “ôn thi môn Toán” hay “học guitar từ con số 0”, và muốn học xong vào ngày nào. Một mô hình lập kế hoạch, một mô hình khác giải thích và trả lời câu hỏi của bạn, mô hình thứ ba soạn bài tập, mô hình thứ tư giải các bài tập đó mà không xem đáp án; những gì không qua kiểm tra sẽ không bao giờ có trong bài học của bạn. Còn khóa học do chính ứng dụng dẫn dắt: ứng dụng tính lại mọi thứ có thể tính được, nhớ những chỗ bạn nhầm lẫn và đưa từng phần quay lại trước khi bạn quên.

Bạn đã biết một phần rồi? Tối đa mười bài tập ngắn sẽ cho thấy bạn biết đến đâu, và kế hoạch bắt đầu từ trình độ hiện tại của bạn. Bạn chọn học ngắn gọn hay kỹ lưỡng, cho cả khóa học hoặc chỉ cho một chủ đề. Hãy thêm giáo trình của bạn, các bài học sẽ bám theo đó và ghi rõ số trang. Tất cả đều chạy tốt trên mô hình của riêng bạn cũng như trên mô hình đám mây.

Một số khóa học đã được thử, và những gì bạn làm trong đó:

- **Một ngôn ngữ:** “Tiếng Anh cho chuyến đi: khách sạn, quán cà phê, đường đi”. Bạn sắp xếp lại một cuộc nói chuyện ở quầy lễ tân, ghép câu từ các mảnh và viết điều mình sẽ nói; phần giải thích vẫn bằng ngôn ngữ của bạn.
- **Một ngôn ngữ lập trình:** “Những chương trình nhỏ bằng Python”, “JavaScript cho trang web”. Bạn nói chương trình in ra gì, điền chỗ còn thiếu, sắp xếp các dòng và tự viết một chương trình.
- **Phòng thủ mạng:** “Từ đầu: người ta xâm nhập thế nào và tự bảo vệ ra sao”. Bạn tìm ra dấu hiệu của một email lừa đảo và chọn cách làm an toàn; sau đó là liên kết, mật khẩu, đăng nhập hai lớp và những bước đầu tiên sau khi bị xâm nhập.
- **Phỏng vấn xin việc:** “Chuẩn bị phỏng vấn vị trí kiểm thử”. Bạn tìm bước sai trong một ca kiểm thử, viết báo cáo lỗi và phân biệt các loại kiểm thử.
- **Trường học và sở thích:** hóa học lớp 8, thủ đô các nước châu Âu, chụp ảnh đẹp bằng điện thoại, học guitar từ đầu.

![Mục tiêu được nhập, kế hoạch theo tuần, một câu ghép sai được giải thích, và một câu hỏi cho Giáo viên](docs/media/learning.webp)

### Mô hình không nhìn thấy khóa của bạn

Đóng `.env` một lần, và không mô hình đám mây nào thấy nội dung bên trong, dù nó thử công cụ hay lệnh nào; mô hình của riêng bạn chỉ thấy khi bạn cho phép. Tác nhân vẫn có thể chuyển một khóa từ mã của bạn vào tệp đó: một thẻ hiện dòng nó muốn thêm, phần còn lại của tệp vẫn đóng, và không có gì được ghi trước khi bạn đồng ý. ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![Một khóa được chuyển từ mã vào tệp .env đã đóng: thẻ với dòng cần thêm, rồi mã đọc khóa từ đó](docs/media/envline.webp)

### Đổi ý? Hoàn tác toàn bộ lượt

Mỗi lượt lưu bản sao các tệp nó đã chạm tới. Xem lại thay đổi rồi khôi phục tất cả bằng hai lần nhấp. Các lượt sau cũng được hoàn tác và tác nhân được báo là các tệp đã được khôi phục.

![Các tệp của một lượt, phần khác biệt và kết quả hoàn tác](docs/media/undo.webp)

### Hoặc khép con mắt của một yêu cầu

Dưới mỗi câu trả lời đã sửa tệp là yêu cầu của bạn cùng một con mắt. Khép nó lại, các dòng của yêu cầu đó rời khỏi mã, còn mọi thứ bạn yêu cầu sau đó vẫn giữ nguyên. Mở nó ra, chúng trở lại. Không cần mô hình hay Git, và những gì bạn tự sửa trong trình soạn thảo không bị động tới.

Một yêu cầu cũ cũng có thể nói lại bằng lời khác: tác nhân chỉ sửa những gì yêu cầu đó đã làm, và không mất gì ở phía sau. Khi các yêu cầu về sau dựa vào nó, chẳng hạn vì dùng một hàm mà nó đã thêm, ứng dụng cho biết là những yêu cầu nào và vì sao, rồi bạn chọn: tác nhân chỉ gỡ riêng yêu cầu này, hoặc chúng cùng đi.

![Ba yêu cầu cho cùng một trang. Yêu cầu thứ hai bị tắt và chỉ dòng của nó rời khỏi trang; nó trở lại rồi được nói bằng lời khác](docs/media/layers.webp)

### Xem mọi thay đổi

Xem từng dòng trong các tệp đã thay đổi trong một lượt, so với đầu cuộc trò chuyện hoặc với Git. Cho phép chỉnh sửa từng tệp, từng phần hoặc cả phiên. Hình trước và sau nằm cạnh nhau, còn `.csv` là một bảng có đánh dấu các ô đã đổi.

![Thay đổi của phiên và phần khác biệt của một tệp](docs/media/changes.png)

### Thời gian đã dùng vào đâu?

Dòng thời gian của lượt trước hết nói bằng lời: lượt chờ điều gì lâu nhất và bước nào tốn nhiều thời gian nhất. Sau đó nó liệt kê các bước của lượt, mỗi bước kèm độ dài và vị trí trong thời gian; các bước ngắn và tác nhân phụ mở ra bằng một lần nhấp. Chế độ xem chi tiết, chọn trong cài đặt, có nhiều số liệu hơn: một dải cho tác nhân và cho từng tác nhân phụ, phóng to đến từng bước, và bộ nhớ đệm máy chủ của từng tác nhân.

![Dòng thời gian của lượt: khoảng chờ lâu nhất bằng lời, tỷ lệ thời gian và các bước của lượt, mỗi bước ở đúng vị trí trong thời gian](docs/media/timeline.png)

### Giao diện theo sở thích

Đổi chủ đề bằng một lần nhấp và xem cuộc trò chuyện thay đổi phía sau cửa sổ cài đặt. Thêm ảnh động SVG, GIF hoặc WebP để hiển thị khi mô hình suy luận hoặc công cụ đang chạy.

![Thử lần lượt các chủ đề, sau đó hiển thị ảnh động suy luận tùy chỉnh](docs/media/customize.webp)

### Dùng ngôn ngữ của bạn

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt và 中文.

![Giao diện lần lượt hiển thị bằng cả mười lăm ngôn ngữ](docs/media/languages.webp)

### Không còn chữ Hán lạc vào câu trả lời

Mô hình nhỏ đang viết tiếng Việt, tiếng Anh hay tiếng Đức đôi khi bỗng chèn một từ tiếng Trung, một từ chữ Kirin hoặc một dấu phẩy rộng. Bật **Cài đặt → Tạo → Bỏ các chữ nước ngoài lạc vào câu trả lời** và chọn “Loại bỏ”: câu trả lời được cắt ngay trước từ đó và mô hình viết tiếp từ chỗ ấy, nên từ đó không vào cuộc trò chuyện, cũng không vào lịch sử của nó. Những chữ viết bạn dùng vẫn được giữ, trích dẫn, bản dịch và mã cũng vậy. Câu lệnh hoặc tên tệp có một chữ cái chỉ trông giống chữ đúng (`соnfig.py` với chữ “о” Kirin) sẽ bị giữ lại một lần.

![Một câu trả lời tiếng Anh có lẫn một từ tiếng Trung; bật một công tắc trong cài đặt, câu trả lời ấy đến mà không còn từ đó](docs/media/letters.webp)

<a name="download"></a>
## Tải xuống

Một dòng trong terminal lấy từ **[trang phát hành](https://github.com/NjProVk/workroom-agent/releases/latest)** tệp dành cho hệ thống của bạn, kiểm tra rồi cài cho tài khoản của bạn. Về sau gõ lại dòng đó, bạn sẽ có phiên bản mới hơn.

Windows, trong PowerShell:

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS và Linux:

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

Với Python 3.11 trở lên, dùng [uv](https://docs.astral.sh/uv/) hoặc pipx. Sau đó `workroom-agent` mở cửa sổ, còn `workroom` mở cùng những cuộc trò chuyện đó trong terminal:

```sh
uv tool install workroom
```

Trong container. Trên máy của bạn, tác nhân chỉ có thư mục mà bạn giao cho nó ([chi tiết](docs/GUIDE.vi.md#in-a-container)):

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

Hoặc lấy một tệp dựng sẵn. Tệp có sẵn Python và mọi thành phần ứng dụng cần:

| Hệ thống | Tệp | Cách dùng |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Cài cho tài khoản của bạn, không cần quyền quản trị. Ứng dụng xuất hiện trong menu Start, lệnh `workroom` có trong terminal, và bản cập nhật cài lên bản hiện có. |
| Windows, không cài đặt | `WorkroomAgent-<version>-windows-x64-portable.zip` | Giải nén ở nơi tùy ý, chạy `Workroom Agent.exe`. |
| macOS 13+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Kéo *Workroom Agent* vào Applications. |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`. Thêm ứng dụng vào menu và `workroom` vào terminal của bạn. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Cấp quyền thực thi bằng `chmod +x` rồi chạy. |
| Linux x64, dạng thư mục | `WorkroomAgent-<version>-linux-x64.tar.xz` | Giải nén và chạy `./workroom-agent`. `./install-desktop-entry.sh` thêm ứng dụng vào menu và `workroom` vào terminal của bạn. |
| Mọi hệ thống, gói nhẹ | `WorkroomAgent-<version>-source.zip` | Khoảng 7 MB, cần Python 3.11+. Giải nén rồi chạy `setup`, sau đó `start` trong thư mục `app/` của gói. |

Tệp `SHA256SUMS.txt` bên cạnh chứa mã kiểm tra của từng tệp. Các bản dựng chưa được ký. Windows có thể hiện *Windows protected your PC* (**More info → Run anyway**). Trên macOS, lần đầu nhấp chuột phải vào ứng dụng rồi chọn **Open**.

Mỗi tệp còn có chứng nhận nguồn gốc bản dựng của GitHub: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` xác nhận tệp được dựng từ kho này bởi quy trình phát hành của nó.

Lệnh `workroom` cho terminal đi kèm các dòng trên, bộ cài Windows và tệp `.deb`; với tệp khác, hãy nhấn **Cài đặt → Giới thiệu → Thêm vào terminal**.

**Bạn cũng cần** Google Chrome hoặc Microsoft Edge. Ứng dụng mở trong cửa sổ của một trong hai trình duyệt, hoặc dùng cửa sổ tích hợp nếu cả hai đều không có. Bạn cần một mô hình qua `llama-server` của [llama.cpp](https://github.com/ggml-org/llama.cpp), Ollama, LM Studio hoặc API tương thích OpenAI.

**Ở lần chạy đầu tiên**, trình thiết lập hỏi ngôn ngữ và giao diện, tìm máy chủ mô hình trên máy hoặc kết nối dịch vụ đám mây với khóa của bạn, rồi hỏi thư mục làm việc. Mở lại trình thiết lập ở **Cài đặt → Kết nối**. Mỗi ngày ứng dụng kiểm tra phiên bản mới trên GitHub Releases một lần. Bạn có thể tắt kiểm tra ở **Cài đặt → Giới thiệu**. Trình cài đặt Windows cập nhật trên bản cài hiện có và giữ lại cuộc trò chuyện cùng cài đặt. **Cài đặt → Hồ sơ** xuất cài đặt ra một tệp không chứa khóa để dùng trên máy khác.

<details>
<summary><b>Chạy từ mã nguồn</b></summary>

Bộ máy thuộc kho mã này (`agent_sim/`), vì vậy chỉ cần sao chép kho một lần.

Trên Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # tạo .venv và cài các gói ứng dụng và bộ máy cần
.\start.bat      # mở Workroom Agent
```

Trên macOS hoặc Linux:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # tạo .venv với Python 3.11+ (trên Mac, chạy brew install python@3.12 trước)
./start.sh       # mở Workroom Agent
```

Trên máy Mac, **Cài đặt → Giới thiệu → Tạo lối tắt** đặt *Workroom Agent.app* trong thư mục Applications, nơi Launchpad và Spotlight có thể tìm thấy. Phím ⌘ có vai trò như Ctrl trong phím tắt. Trên Windows, nút này đưa ứng dụng vào menu Start.

```powershell
.\start-console.bat    # mở cửa sổ bảng điều khiển để xem đầu ra của ứng dụng
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # dùng cửa sổ Qt tích hợp thay cho Chrome/Edge
```

Tạo tệp phát hành bằng `python packaging/build_bundle.py full` trên từng hệ thống. Với gói nhẹ, dùng `source`. `.github/workflows/release.yml` tạo tất cả các gói từ thẻ phiên bản.

</details>

<details>
<summary><b>Trong terminal, không cần cửa sổ</b></summary>

`setup` thêm lệnh `workroom` vào các terminal của bạn. Lần đầu nó hỏi làm việc với mô hình nào, sau đó làm việc trong thư mục nơi bạn gõ lệnh:

```sh
workroom                            # cuộc trò chuyện mới trong thư mục này
workroom "sửa bài kiểm thử bị lỗi"  # ... kèm tin nhắn đầu tiên
workroom continue                   # cuộc trò chuyện gần nhất của thư mục này
workroom chats                      # tất cả; cuộc nào đang chờ có thể trả lời ngay trong danh sách
workroom run "..." --allow "npm *"  # một việc cho tập lệnh, có mã thoát
workroom check                      # mô hình, khóa, thư mục hay mạng đang có vấn đề gì
workroom serve                      # toàn bộ cửa sổ trong trình duyệt, từ máy chủ qua SSH
workroom help
```

Với máy chủ hoặc máy nhỏ, hãy chỉ cài terminal: `./setup.sh --console` (`setup.bat --console`) chiếm khoảng 750 MB thay vì 1,6 GB, không có cửa sổ và không cần các thư viện của môi trường desktop.

Bộ máy còn có một bảng điều khiển đơn giản của riêng nó, không cần Qt và chạy được ở nơi Qt không có gói: `start-cli.bat` (`./start-cli.sh`), `workroom-cli.cmd` trong bản dựng cho Windows, và `--cli` sau trình khởi động trong bản dựng cho macOS và Linux. Nó có cài đặt riêng trong `~/.agent_sim/config.ini`. Tất cả có trong [hướng dẫn](docs/GUIDE.vi.md#cùng-những-cuộc-trò-chuyện-đó-trong-terminal).

</details>

<a name="all-features"></a>
## Tất cả tính năng

<details>
<summary><b>Cuộc trò chuyện và không gian làm việc</b></summary>

- Không gian làm việc có tên, một hoặc nhiều thư mục và các cuộc trò chuyện, hiển thị theo dạng cây.
- Mở nhiều cuộc trò chuyện cùng lúc, mỗi cuộc có tiến trình bộ máy, quyền, bộ nhớ và kết nối MCP riêng. Danh sách cho biết mỗi cuộc đang ra sao: tác nhân đang làm việc, ba tác nhân phụ đang bận, cuộc trò chuyện chờ bạn trả lời.
- Mô hình tự đặt tên cho cuộc trò chuyện mới, ở dòng đầu tiên của câu trả lời đầu tiên. Tên do bạn đặt không bao giờ bị thay.
- Hai cuộc trò chuyện cạnh nhau, mục lục cho cuộc trò chuyện dài, dấu trang, ghi chú của riêng bạn và tìm kiếm qua mọi cuộc trò chuyện với bộ lọc.
- Chỉnh sửa, xóa hoặc gửi lại tin nhắn. Tách một cuộc trò chuyện mới từ bất kỳ tin nhắn nào. Tạo lại câu trả lời và giữ các bản trước.
- “Hỏi về nội dung này”: chọn văn bản trong câu trả lời để trích dẫn trong tin nhắn tiếp theo.
- Nội dung trực quan trong câu trả lời gồm bản mẫu, sơ đồ và biểu đồ nhỏ theo màu giao diện của bạn, với các nút chèn câu trả lời vào ô nhập tin nhắn.
- Nội dung đa phương tiện trong câu trả lời: hình ảnh, GIF, video hoặc âm thanh mà tác nhân nêu bằng đường dẫn hoặc liên kết được hiện ngay trong cuộc trò chuyện và mở lớn hơn khi nhấp. GIF có thể đứng yên cho đến khi mở; tệp từ web chỉ được tải khi bạn cho phép.
- Tệp của dự án trong một thẻ phía trên cuộc trò chuyện: thư mục ở bên trái, tệp đang mở ở cạnh, tìm theo một phần tên. Hình, âm thanh, video, bảng (`.csv`) và mảng NumPy hiện đúng như vốn có, còn hình đã đổi nằm cạnh hình cũ.
- Mã trong tin nhắn nằm trong một khối riêng có đánh số dòng: gõ ba dấu backtick và một dấu cách, hoặc dán mã vào. Danh sách đã bắt đầu sẽ tự tiếp tục.
- Các cuộc trò chuyện đang chờ bạn nằm phía trên danh sách, kèm điều mỗi cuộc cần; `F8` đưa tới cuộc tiếp theo.
- Tin nhắn chờ khi máy chủ mô hình đang tắt hoặc còn tải, rồi tự gửi khi máy chủ trả lời; có thể khởi động máy chủ ngay từ cuộc trò chuyện.
- Đường dẫn trong câu trả lời là liên kết. Nhấp để mở tệp tại dòng cần xem hoặc xem các thay đổi.
- Kéo thả hoặc dán hình ảnh và tệp.
- Hỏi về bất cứ thứ gì trên màn hình: `Ctrl+Alt+S` trong bất kỳ chương trình nào, rồi một cửa sổ hoặc một phần màn hình, và một thẻ nhỏ trả lời ngay bên cạnh. “Tiếp tục trong cuộc trò chuyện” biến nó thành một cuộc trò chuyện.
- Nhập phiên từ dòng lệnh của bộ máy, xuất cuộc trò chuyện dưới dạng Markdown hoặc HTML.
- Cuộc trò chuyện đã xóa nằm trong thùng rác. Cơ sở dữ liệu được sao lưu mỗi ngày.

</details>

<details>
<summary><b>Tác nhân làm việc</b></summary>

- Các chế độ cấp quyền (hỏi trước khi thay đổi, chấp nhận chỉnh sửa, chỉ lập kế hoạch hoặc toàn quyền) và quy tắc cho phép, hỏi và từ chối.
- Ít câu hỏi hơn: cho phép một loại lệnh (`npm run build *`) đến hết cuộc trò chuyện, hoặc luôn luôn trong dự án này, ngay trên thẻ của nó, và rút lại bằng một lần bấm.
- Mô tả ngắn của tác nhân về mục đích của từng lệnh, hiển thị phía trên lệnh trong cuộc trò chuyện, danh sách lệnh chạy nền và thẻ phê duyệt.
- Bước lập kế hoạch trước mỗi lượt có thể đọc dự án và có thể bật tắt theo từng tin nhắn.
- Danh sách việc cần làm của tác nhân cập nhật trực tiếp phía trên ô soạn tin.
- `/goal <condition>` duy trì công việc qua từng lượt cho tới khi kiểm tra xác nhận điều kiện đã đạt.
- Tác nhân phụ chạy nền hoặc lần lượt, mỗi tác nhân có tab và cuộc trò chuyện riêng. Bạn có thể nhắn cho tác nhân phụ khi nó đang làm việc: dưới nhật ký của nó có một ô nhập, và nó đọc tin khi bước hiện tại kết thúc.
- Tin nhắn gửi trong khi tác nhân làm việc chờ bước hiện tại kết thúc. Chọn **Gửi ngay** để chuyển tin nhắn tức thì.
- “Dừng suy luận” khi mô hình suy luận quá lâu. Sau đó mô hình làm tiếp dựa trên những gì đã tìm được.
- Kỹ năng: `/skill-name task` chạy kỹ năng đã cài cùng tin nhắn của bạn, `/skills` liệt kê kỹ năng.
- Lệnh gạch chéo của riêng bạn (Cài đặt → Lệnh): một tên và một đoạn văn có chỗ cho những gì bạn gõ sau đó. Lệnh gửi đoạn văn, đặt nó vào ô tin nhắn, mở cuộc trò chuyện mới với nó hoặc giao nó cho một tác nhân phụ.
- Máy chủ MCP, bao gồm quyền truy cập Internet (trang web dưới dạng văn bản đã lọc bỏ phần thừa, API và DNS) và trình duyệt do tác nhân điều khiển mà bạn có thể theo dõi và tiếp quản.
- Hook chạy tập lệnh của bạn trước hoặc sau lệnh gọi công cụ để kiểm tra, từ chối, đổi tham số hoặc chạy trình kiểm tra mã.
- Hoàn tác lượt khôi phục tệp do tác nhân ghi và tệp do lệnh của nó thay đổi. Một kho Git ẩn cho mỗi cuộc trò chuyện giữ các bản sao. `.git` của dự án được giữ nguyên.
- Các yêu cầu có thể tắt từng cái một: con mắt dưới câu trả lời lấy các dòng của một yêu cầu ra khỏi tệp rồi đưa trở lại, dù sau đó có gì. Yêu cầu cũ có thể sửa lời, và tác nhân chỉ sửa các dòng của chính nó.
- Bộ nhớ: các ghi chú tác nhân giữ cho mọi cuộc trò chuyện và cho từng dự án, mỗi ghi chú cho biết nó đến từ đâu, có hiệu lực bao lâu và đã giúp ích bao nhiêu lần. Một dòng dưới câu trả lời nêu các ghi chú đã dùng. Chỉ dẫn dự án nằm trong `AGENTS.md`.
- Làm mẫu một lần: ghi lại những gì bạn làm trên một trang web trong bảng trình duyệt, và ứng dụng tự làm lại, không cần mô hình, bằng một nút, theo lịch hoặc cho một trình theo dõi. Mật khẩu không được ghi lại, và trước khi thanh toán, gửi hoặc xóa, ứng dụng sẽ hỏi.
- Trình theo dõi: ứng dụng để mắt đến một trang, một nguồn tin, một giá trị, một thư mục, một máy chủ hoặc một lệnh. Khi có thay đổi đúng như bạn đã nói, ứng dụng báo cho bạn hoặc giao tác vụ cho tác nhân ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Các cuộc trò chuyện nhắn cho nhau: tác nhân của một cuộc nhờ cuộc khác chờ, hỏi hoặc chuyển những gì tìm được. Bạn được hỏi trước tin nhắn đầu tiên, và lời nhờ chờ vẫn còn sau khi khởi động lại máy tính.
- Học tập: khóa học cho mọi mục tiêu. Các mô hình bạn chọn lập kế hoạch, giải thích và soạn bài tập; ứng dụng tìm hiểu bạn đã biết gì, kiểm tra từng bài tập trước khi bạn thấy, giữ nhịp học và cho bạn ôn lại những gì sắp quên. Mỗi chủ đề có thể học ngắn gọn hay kỹ lưỡng, tùy bạn.
- Trợ giúp của mô hình mạnh hơn: khi ghi nhận của chính ứng dụng cho thấy mô hình của cuộc trò chuyện bị kẹt, một thẻ đề nghị hỏi mô hình khác, kèm chi phí dự kiến và đúng văn bản sẽ được gửi đi.
- Các máy tính, máy chủ và điện thoại khác của bạn (Cài đặt → Thiết bị): tác nhân chạy lệnh, chuyển tệp, thấy màn hình bạn đã mở cho nó và dùng chuột, bàn phím ở đó, và mỗi lệnh gọi đều hỏi, với đúng các thiết bị ghi trên thẻ.
- Nghiên cứu: tác nhân chạy nhiều truy vấn cùng lúc, đọc các trang, ghi chú kèm trích dẫn được ứng dụng kiểm tra và dẫn nguồn đã đọc. Có hồ sơ cho câu hỏi kỹ thuật, khoa học, tin tức và các chủ đề khác, cùng các dịch vụ tìm kiếm tích hợp sẵn (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) và dịch vụ riêng như máy chủ SearXNG của bạn hoặc API trả phí. Trước lần tìm kiếm đầu tiên, tác nhân hiện kế hoạch (nó hiểu gì và sẽ làm rõ gì) rồi chờ bạn trả lời.
- Chữ viết lạ được bỏ khỏi câu trả lời ngay khi đang truyền: một từ tiếng Trung hay chữ Kirin mà mô hình cục bộ chèn vào văn bản ngôn ngữ khác. Lệnh gọi có tên tệp hoặc câu lệnh chứa chữ cái trông giống hệt của bảng chữ khác bị giữ lại một lần.
- Hàng đợi nhiệm vụ mà tác nhân làm lần lượt, kèm bản tóm tắt, và bảng các cuộc trò chuyện theo việc chúng đang làm.
- Kiểm tra riêng của dự án (linter, kiểm thử, build) khi một lượt kết thúc; phần thất bại được gửi lại cho tác nhân.
- Một dòng dưới câu trả lời: điều gì đã được kiểm tra sau lần sửa cuối, điều gì thất bại và điều gì chưa làm, theo ghi nhận của chính ứng dụng và không hỏi mô hình nào.
- Thư viện dự án: PDF, Word, Markdown và trang web mà tác nhân tìm kiếm và trích dẫn.
- Trang web cần JavaScript được đọc qua Chrome ẩn, mọi yêu cầu của trang đều được kiểm tra như yêu cầu của chính tác nhân.
- Trang cho điện thoại trong mạng của bạn.
- Tác vụ theo lịch và thông báo trên màn hình máy tính.
- Máy tính không ngủ khi tác nhân đang làm việc, và khi xong hết có thể tự ngủ hoặc tắt.

</details>

<details>
<summary><b>Những gì vẫn là của bạn</b></summary>

- Khóa: tệp, thư mục, mẫu tên và cả dự án đóng với các mô hình AI. Nội dung của chúng được cắt khỏi mọi yêu cầu ngay trước khi gửi đi; mô hình của riêng bạn có thể đọc những gì bạn cho phép ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Bí mật theo tên: mật khẩu hoặc mã thông báo chỉ cần ghi một lần, và mô hình thấy `[[SECRET:name]]` ở chỗ của nó. Giá trị chỉ được đưa vào khi một công cụ chạy, sau câu hỏi nêu rõ bí mật nào và nó đi đâu.
- Tác nhân có thể thêm một dòng vào tệp `.env` đã đóng mà không thấy nội dung tệp.
- Khóa và mật khẩu gặp trong lúc làm việc, có tên hay không, đều được giấu khỏi các mô hình bên ngoài máy.
- Commit hoặc push có chứa khóa sẽ hỏi trước, với các tệp và dòng ghi trên thẻ.
- Công cụ MCP đã bị máy chủ của nó thay đổi kể từ lần đầu bạn thấy sẽ bị giữ lại cho đến khi bạn xem những gì đã thay đổi.
- Quy tắc hai điều: cuộc trò chuyện đã đọc nội dung bên ngoài và chạm vào dữ liệu riêng tư sẽ hỏi trước khi gửi bất cứ thứ gì ra ngoài.
- Chương trình bảo mật: giới hạn cho việc kiểm thử bảo mật được cho phép, với mục tiêu, tốc độ và nhật ký của mọi yêu cầu ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter: chiếc khiên cạnh mỗi công ty cho biết họ làm gì với yêu cầu của bạn, và một công tắc chỉ giữ lại những bên không lưu gì.

</details>

<details>
<summary><b>Thông báo, webhook và sơ đồ</b></summary>

- Kênh thông báo: Telegram, ntfy, Gotify, Pushover, Slack, Discord, email (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip và webhook JSON chung với mẫu nội dung tùy chỉnh. Từng kênh có thể nhận sự kiện lượt hoàn tất hoặc thất bại, yêu cầu cấp quyền, câu hỏi, tin nhắn tác nhân, tác vụ webhook hoặc sơ đồ.
- Kênh hai chiều trả lời tác nhân: ntfy (nút), Matrix (văn bản hoặc 👍 / 👎), Zulip (văn bản), Telegram (nút và trả lời) và máy chủ của bạn (qua webhook chung). Kênh một chiều chỉ nhận. Ứng dụng dùng câu trả lời đến đầu tiên từ bất kỳ kênh nào.
- Một kênh riêng là một tệp Python trong thư mục kênh. Biểu mẫu trong Cài đặt được dựng từ các trường của tệp ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). “Sao chép hướng dẫn cho AI” tạo chỉ dẫn để AI viết tệp giúp bạn.
- Webhook có mã thông báo, thư mục, chỉ dẫn và chế độ cấp quyền riêng. Sau khi chạy, ứng dụng có thể tạo commit Git hoặc đẩy thay đổi, chạy lệnh và gửi thông báo. Có địa chỉ trạng thái và `--server` cho máy không có màn hình ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Sơ đồ nối các khối có prompt, công cụ, MCP và tác nhân phụ riêng qua các điều kiện. Khối chính kiểm tra kết quả rồi gửi lại việc cần sửa. Bạn có thể giới hạn số bước và đặt hành động sau khi chạy xong ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Mô hình cục bộ</b></summary>

- Mô hình của riêng bạn chỉ với một lần bấm: ứng dụng chọn bản dựng engine và mô hình phù hợp với card đồ họa và bộ nhớ của máy tính này, tải xuống (ngắt hay tạm dừng đều không mất gì), kiểm tra SHA-256, khởi động mô hình rồi yêu cầu nó đưa ra một câu trả lời và một lệnh gọi công cụ. Engine, bản dựng, mô hình, các thư mục và mirror của Hugging Face đều có thể thay đổi.
- Kết nối đã lưu: mô hình trên máy của bạn và dịch vụ đám mây nằm cạnh nhau, chuyển đổi bằng một lần nhấp, và mỗi cuộc trò chuyện giữ kết nối của mình.
- Máy chủ mô hình do ứng dụng khởi động (Cài đặt → Máy chủ mô hình): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM hoặc lệnh của riêng bạn, với thiết lập sẵn. Chương trình và mô hình được tìm trên máy này, tệp thị giác của mô hình đi kèm, và máy chủ được theo dõi đến khi trả lời.
- Yêu cầu lập kế hoạch lặp lại yêu cầu làm việc, nên cả hai dùng chung bộ nhớ đệm của máy chủ.
- Lịch sử giữ mỗi tin nhắn đúng như máy chủ đã đọc, cùng kế hoạch và ghi chú làm việc, nên yêu cầu tiếp theo bắt đầu bằng yêu cầu trước. Những máy chủ chỉ giữ bộ nhớ đệm ở nơi một yêu cầu kết thúc (Strata, llama.cpp với mô hình lai) chỉ đọc phần mới.
- Chế độ cấp quyền và danh sách công cụ cần cấp quyền đi cùng tin nhắn. Công cụ tải theo nhu cầu được gọi qua một công cụ cố định nên danh sách công cụ không thay đổi.
- Slot llama.cpp: mỗi cuộc trò chuyện giữ slot riêng, tác nhân phụ dùng slot còn trống. Với `--slot-save-path`, bộ nhớ đệm của cuộc trò chuyện được lưu trên ổ đĩa máy chủ khi slot bị chiếm và tải lại sau đó.
- Chỉ báo ngữ cảnh dùng số liệu máy chủ báo về. Ngữ cảnh có thể tự động nén. Khi mô hình im lặng, ứng dụng ngừng chờ. Lượt bị gián đoạn do mạng được thử lại, sau đó dùng mô hình dự phòng nếu cần.
- Việc nén do bạn điều khiển: chỉ dẫn cố định về những gì bản tóm tắt giữ lại, các tin nhắn được ghim giữ nguyên từng chữ, và các tin nhắn bị thay thế được lưu đầy đủ trong thư mục cuộc trò chuyện để tác nhân tra cứu. Chính bản tóm tắt được viết trong yêu cầu đã lưu đệm của cuộc trò chuyện.
- Số liệu của mọi cuộc trò chuyện: token, thời gian và mức dùng bộ nhớ đệm theo ngày và mô hình, cùng các lượt dài nhất.

</details>

<details>
<summary><b>Giao diện</b></summary>

- 15 ngôn ngữ, cả cửa sổ được đảo chiều cho tiếng Ả Rập và tiếng Urdu; chủ đề sáng, tối và tùy chỉnh. Bạn có thể dán JSON do AI viết theo hướng dẫn định dạng tích hợp.
- Trợ năng: tỷ lệ giao diện và cỡ chữ, phông chữ dễ đọc hơn, độ tương phản cao, màu cho người mù màu, bố cục cho người thuận tay trái, phím cho một tay, trình đọc màn hình ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Biểu tượng, logo và ảnh động riêng (SVG, GIF, WebP hoặc PNG khi mô hình suy luận hoặc công cụ chạy).
- Tiện ích mở rộng: khối nhỏ chạy cách ly có tab, bảng hoặc một dòng dưới ô soạn tin ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Nhập giọng nói qua máy chủ nhận dạng của bạn (whisper.cpp hoặc tương thích OpenAI).
- Đọc to câu trả lời bằng giọng của hệ thống hoặc máy chủ giọng nói của riêng bạn; bỏ qua mã, liên kết và bảng.
- Phím tắt cho các thao tác, bảng lệnh và biểu tượng ở khay hệ thống.
- Phím của riêng bạn: bất kỳ lệnh nào trong bảng lệnh, một cài đặt, cuộc trò chuyện, thư mục, liên kết, sơ đồ, tác vụ theo lịch hoặc một đoạn văn bản của bạn. Phím đã dùng cho biết đang dùng cho việc gì và gợi ý các phím trống gần đó.

Bạn có thể tắt từng tính năng thay đổi cách tác nhân làm việc trong Cài đặt.

</details>

<a name="faq"></a>
## FAQ

**Mô hình nào dùng được?** Bất kỳ mô hình nào có API tương thích OpenAI. Ứng dụng được tối ưu cho `llama-server` của llama.cpp và hỗ trợ bộ nhớ đệm prompt, slot và số đếm token của nó. Ollama, OpenRouter và các máy chủ tương thích khác cũng hoạt động. Mô hình gọi công cụ tốt cho kết quả tốt hơn vì tác nhân chỉnh sửa tệp và chạy lệnh qua công cụ.

**Mã của tôi được gửi đi đâu?** Chỉ đến máy chủ mô hình bạn cấu hình. Với llama.cpp cục bộ, dữ liệu vẫn nằm trên máy bạn.

**Vì sao bộ máy tách riêng?** Bộ máy (`agent_sim/` trong kho mã) cũng có thể chạy độc lập như tác nhân dòng lệnh (`--cli`). Ứng dụng máy tính chạy một tiến trình bộ máy cho mỗi cuộc trò chuyện và giữ nguyên cấu hình bộ máy.

**Dữ liệu của tôi ở đâu?** Trong thư mục dữ liệu ứng dụng, mở từ **Cài đặt → Giới thiệu**. Thư mục chứa lịch sử trong SQLite, cài đặt, sổ tay và tệp đính kèm. Khóa API được bảo vệ bằng Windows DPAPI hoặc kho khóa hệ thống trên Linux. `scripts/recover_chats.py` tìm các cuộc trò chuyện đã bị xóa khỏi cơ sở dữ liệu trong bản sao thư mục.

**Có dùng được trên macOS không?** Có, từ phiên bản 13, với cả Apple silicon lẫn Intel: ứng dụng nằm trong Applications như mọi ứng dụng khác, còn bản sao mã nguồn chạy bằng `./setup.sh` và `./start.sh`. Trước khi phát hành, mỗi phiên bản đều được cài và mở trên cả hai loại Mac, trên máy của GitHub. Chưa có ai làm việc lâu với nó ở đó, nên rất mong nhận phản hồi.

**Tôi có thể trả lời tác nhân từ điện thoại không?** Có. Cấu hình Telegram, ntfy, Matrix hoặc Zulip trong “Cài đặt → Thông báo” để nhận và trả lời yêu cầu cấp quyền và câu hỏi của tác nhân tại đó. Một điện thoại trong mạng của bạn cũng có thể mở trang riêng (Cài đặt → Điện thoại): các cuộc trò chuyện, phê duyệt, tin nhắn cho tác nhân và các tệp đã thay đổi; vào bằng mã hiển thị trên máy tính.

**Đã thử với mô hình thật chưa?** Rồi, hai lần trong tháng 12 năm 2026, trên Windows, mỗi lần 23 kịch bản: từ trò chuyện thường đến việc viết mã có cấp quyền, tác nhân phụ, máy chủ MCP, sơ đồ và nghiên cứu. Lần đầu với Qwen4 35B-A3B cục bộ (Q6, qua Strata trên một GPU): không có gì bị treo, nhưng lần chạy tìm ra 13 lỗi. Lần sau với DeepSeek V4.1 Flash trên đám mây, qua OpenRouter, thêm cả một webhook và trình duyệt tích hợp: thêm bốn lỗi. Tất cả đã được sửa, và sau đó toàn bộ các kịch bản của lần thứ hai đều đạt trên mã đã sửa; kết quả được kiểm tra trên đĩa, không dựa vào lời của mô hình. Lượt cuối này tốn 0,09 USD. Chưa thử với mô hình: Linux (ở đó có kiểm thử tự động), macOS, kênh thông báo, trang cho điện thoại và giọng nói. Tác giả dùng Workroom Agent mỗi ngày với các mô hình cục bộ và trên đám mây.

## Hạn chế đã biết

- Muốn lưu bộ nhớ đệm cuộc trò chuyện xuống ổ đĩa, hãy khởi chạy llama.cpp với `--slot-save-path`. Tệp của cuộc trò chuyện dài có thể chiếm hàng trăm MB đến vài GB.
- Chế độ xem tệp và phần khác biệt chỉ để đọc. Tác nhân thực hiện chỉnh sửa.
- Mỗi sơ đồ chạy từng khối một. Chưa hỗ trợ nhánh song song.
- Trên Mac, mỗi phiên bản đều được cài và mở tự động, nhưng chưa có ai làm việc lâu với nó ở đó.

## Phát triển

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # chỉ khi chưa cài Chrome
.\.venv\Scripts\python.exe -m pytest -q tests
```

Các bài kiểm thử dùng bộ máy thật (`agent_sim/`) và máy chủ cục bộ tương thích OpenAI trả lời theo kịch bản, không gọi mô hình thật. `scripts/demo/record.py` ghi các GIF ở trên theo cách đó và cần ffmpeg. Kiểm thử riêng của bộ máy: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. Lần chạy với mô hình thật được mô tả trong [FAQ](#faq).

`scripts/check_private.py` kiểm tra trước mỗi commit. `setup` bật hook, hoặc bạn có thể bật bằng `git config core.hooksPath .githooks`. Kiểm tra chặn kỹ năng, công cụ MCP, `config.ini`, cuộc trò chuyện và khóa từ thư mục bộ máy cũng như tệp nhắc đến thư mục cá nhân của bạn.

```text
workroom-agent/
├── main.py                 # điểm vào: cửa sổ hoặc --cli cho bảng điều khiển (sim_gui/launch.py)
├── agent_sim/              # bộ máy: tác nhân, công cụ, MCP, kỹ năng, tác nhân phụ và bảng điều khiển
├── sim_gui/
│   ├── app.py              # khởi động và cửa sổ Qt dự phòng
│   ├── web_host.py         # cửa sổ Chrome/Edge, WebSocket cục bộ và các trang
│   ├── bridge.py           # yêu cầu từ trang, cuộc trò chuyện và truyền theo luồng
│   ├── channel_hub.py      # kênh thông báo: thẻ và câu trả lời
│   ├── webhooks.py         # máy chủ webhook và các lần chạy
│   ├── schemes.py          # sơ đồ: khối, liên kết và khối chính
│   ├── terminal_host.py    # bảng điều khiển của các cuộc trò chuyện
│   ├── engine/             # tiến trình bộ máy: worker, hàng đợi mô hình, slot, hook, kiểm tra…
│   ├── services/           # cài đặt, lưu trữ, tìm kiếm, kỹ năng, thống kê, giọng nói, bảng điều khiển, kênh…
│   ├── frontend/           # HTML, CSS và JavaScript của giao diện, bản dịch
│   └── builtin_extensions/ # dòng thời gian của lượt
├── scripts/                # bản dịch, khôi phục cuộc trò chuyện, ghi demo, kiểm tra tệp riêng tư
├── docs/                   # hướng dẫn, định dạng tiện ích mở rộng và chủ đề, kiến trúc, đa phương tiện
├── packaging/              # bản dựng phát hành cho Windows, macOS và Linux
└── tests/
```

HTML, CSS và JavaScript hiển thị giao diện. Python xử lý tiến trình, quyền, tệp, cài đặt, khóa và lưu trữ. Không cần Node.js hay bước dựng frontend.

## Bản dịch

Văn bản giao diện nằm trong [sim_gui/frontend/locales](sim_gui/frontend/locales) và `en.json` là nguồn. Để thêm ngôn ngữ, sao chép `en.json`, đặt tên theo mã ngôn ngữ (`pt-BR.json`), dịch các giá trị rồi đặt `languageName`. [scripts/locales.py](scripts/locales.py) kiểm tra các bản dịch đầy đủ:

```powershell
python scripts/locales.py check            # kiểm tra mỗi ngôn ngữ có đủ chuỗi và cùng {placeholders}
python scripts/locales.py missing todo     # xuất chuỗi còn thiếu bằng tiếng Anh, mỗi ngôn ngữ một tệp
python scripts/locales.py merge todo       # hợp nhất các tệp đã dịch
```

Hướng dẫn chi tiết cho từng phần của ứng dụng nằm trong [docs/GUIDE.vi.md](docs/GUIDE.vi.md).

## Giấy phép

[Giấy phép Apache 2.0](LICENSE). Bạn được dùng, sửa và chia sẻ, kể cả cho mục đích thương mại; hãy giữ nguyên thông báo bản quyền và giấy phép.
