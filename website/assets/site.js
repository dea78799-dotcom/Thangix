(() => {
  const root = document.getElementById("main");
  const nav = document.getElementById("topnav");
  const menuButton = document.getElementById("menu-toggle");
  const year = document.getElementById("year");
  if (year) year.textContent = new Date().getFullYear();

  const pages = {
    "/": { title: "Trang chủ", section: "home" },
    "/docs": { title: "Tài liệu", section: "docs" },
    "/tutorials": { title: "Hướng dẫn", section: "tutorials" },
    "/playground": { title: "Playground", section: "playground" },
    "/models": { title: "Models", section: "models" },
    "/use-cases": { title: "Ứng dụng", section: "use-cases" },
    "/api": { title: "API Reference", section: "api" },
    "/libraries": { title: "Thư viện", section: "libraries" },
    "/examples": { title: "Ví dụ", section: "examples" },
    "/releases": { title: "Phiên bản", section: "releases" },
    "/community": { title: "Cộng đồng", section: "community" },
    "/about": { title: "Giới thiệu", section: "about" }
  };

  const cards = [
    ["/docs", "▤", "Tài liệu ngôn ngữ", "Cú pháp, kiểu dữ liệu, hàm, vòng lặp và quy tắc import."],
    ["/playground", "⌘", "Playground", "Giao diện thử nghiệm để chuẩn bị tích hợp trình chạy thật."],
    ["/tutorials", "◫", "Học Thangix", "Lộ trình học từ chương trình đầu tiên đến cấu trúc dữ liệu."],
    ["/models", "◇", "Models", "Định hướng tích hợp mô hình AI/ML khi runtime và thư viện hỗ trợ."],
    ["/libraries", "▦", "Standard Library", "Tra cứu các module chuẩn được đóng gói cùng interpreter."],
    ["/examples", "{ }", "Code examples", "Xem chương trình mẫu và mở mã nguồn tương ứng."],
    ["/api", "⌁", "API Reference", "Tổng quan CLI, Python API và các module chuẩn hiện có."],
    ["/releases", "↗", "Phiên bản", "Theo dõi phiên bản, thay đổi và ghi chú phát hành."],
    ["/community", "◎", "Cộng đồng", "Báo lỗi, đề xuất và theo dõi phát triển trên GitHub."]
  ];

  const shell = (eyebrow, title, description, body) => `
    <section class="page-head"><div class="container"><span class="eyebrow">${eyebrow}</span><h1>${title}</h1><p>${description}</p></div></section>
    <div class="container">${body}</div>`;

  const code = (value) => `<pre class="code-block"><code>${value.replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;")}</code></pre>`;

  function home() {
    return `
      <section class="container hero">
        <div><span class="eyebrow">Programming language · v1.3.0</span>
          <h1>Build ideas.<br><span>With Thangix.</span></h1>
          <p class="lead">Một ngôn ngữ lập trình đa mục đích đang phát triển, với lexer, parser, AST và tree-walk interpreter riêng. Bắt đầu từ tài liệu, ví dụ và công cụ dành cho developer.</p>
          <div class="actions"><a class="button primary" href="/docs">Đọc tài liệu <span>→</span></a><a class="button" href="/examples">Xem ví dụ</a></div>
          <div class="stat-row"><div class="stat"><strong>v1.3.0</strong><span>Compiler hiện tại theo README</span></div><div class="stat"><strong>Python 3.10+</strong><span>Runtime requirement</span></div><div class="stat"><strong>0 dependency</strong><span>Third-party packages bắt buộc</span></div></div>
        </div>
        <div class="terminal"><div class="terminal-head"><i class="dot"></i><i class="dot"></i><i class="dot"></i><span style="margin-left:8px">hello.thx</span></div><pre><span class="comment">// Your first Thangix program</span>
<span class="kw">let</span> language = <span class="str">"Thangix"</span>
<span class="kw">let</span> year = <span class="num">2026</span>

print(<span class="str">"Hello from "</span> + language)
print(<span class="str">"Build: "</span> + to_string(year))

<span class="kw">if</span> year >= <span class="num">2026</span> {
    print(<span class="str">"Ready to learn."</span>)
}</pre></div>
      </section>
      <section class="container section"><div class="section-head"><div><span class="eyebrow">Explore Thangix</span><h2>Mọi thứ dành cho developer</h2><p class="muted">Đi thẳng đến khu vực bạn cần.</p></div><a class="button" href="/docs">Tất cả tài liệu →</a></div>
        <div class="grid">${cards.map(c=>`<a class="card" href="${c[0]}"><span class="card-icon">${c[1]}</span><span class="arrow">↗</span><h3>${c[2]}</h3><p>${c[3]}</p></a>`).join("")}</div>
      </section>
      <section class="container section"><div class="notice"><strong>Trạng thái phát triển:</strong> Website đang ở giai đoạn nền tảng. Playground hiện là bản xem trước giao diện; tính năng thực thi sẽ chỉ bật sau khi tích hợp interpreter thật và kiểm thử giới hạn an toàn.</div></section>`;
  }

  function docs() {
    const body = `
      <div class="content-layout"><aside class="side-nav"><strong>Trong tài liệu</strong><a href="#start">Bắt đầu</a><a href="#syntax">Cú pháp cơ bản</a><a href="#flow">Điều kiện & vòng lặp</a><a href="#functions">Hàm & struct</a><a href="#imports">Import an toàn</a><a href="#diagnostics">Diagnostics</a></aside>
      <article class="article">
        <h2 id="start">Bắt đầu</h2><p>Thangix hiện chạy bằng Python 3.10 trở lên và không yêu cầu thư viện bên thứ ba. Mã nguồn chương trình dùng phần mở rộng <code>.thx</code>.</p>
        ${code("python -m thangix examples/hello.thx\npython -m thangix --version")}
        <h2 id="syntax">Cú pháp cơ bản</h2><p>Khai báo biến bằng <code>let</code>. Kiểu dữ liệu gồm số nguyên, số thực, chuỗi, boolean, null, mảng và dictionary.</p>
        ${code('let name = "Thangix"\nlet values = [10, 20, 30]\nprint("Hello " + name)\nprint(values[0])')}
        <h2 id="flow">Điều kiện và vòng lặp</h2><p>Ngôn ngữ hỗ trợ <code>if/else</code>, <code>while</code>, <code>for/in</code>, <code>break</code> và <code>continue</code>.</p>
        ${code('let count = 0\nwhile count < 3 {\n    print(count)\n    count = count + 1\n}\n\nfor item in [10, 20, 30] {\n    print(item)\n}')}
        <h2 id="functions">Hàm và struct</h2><p>Hàm được khai báo bằng <code>fn</code>; struct hỗ trợ fields, methods và <code>self</code>.</p>
        ${code('fn add(a, b) {\n    return a + b\n}\n\nprint(add(2, 3))')}
        <h2 id="imports">Import an toàn</h2><div class="notice warning">Chỉ các module chuẩn nằm trong allowlist mới được import. Đường dẫn file, URL, module ngoài và module tự tạo <code>.thx</code> đều chưa được hỗ trợ. Không tìm kiếm module trên filesystem hoặc mạng.</div>
        ${code("import math\nimport string\nprint(math.sqrt(81))\nprint(string.upper(\"hello\"))")}
        <h2 id="diagnostics">Diagnostics</h2><p>Compiler cung cấp mã lỗi ổn định cho lexer, parser, runtime, standard library và lỗi tải source từ CLI. Ví dụ: <code>E2001</code> biến chưa khai báo, <code>E2003</code> chia cho 0, <code>E3007</code> đường dẫn file bị chặn.</p>
        <p><a class="button" href="https://github.com/dea78799-dotcom/Thangix/tree/main/docs" target="_blank" rel="noopener noreferrer">Mở tài liệu nguồn trên GitHub ↗</a></p>
      </article></div>`;
    return shell("Documentation", "Tài liệu Thangix", "Tổng quan ngôn ngữ dựa trên những tính năng đã được mô tả trong repository. Tài liệu chi tiết sẽ tiếp tục được đồng bộ với compiler.", body);
  }

  function tutorials() {
    const items = [
      ["01","Chương trình đầu tiên","Tạo file .thx, chạy bằng CLI và dùng print()."],
      ["02","Biến và kiểu dữ liệu","let, số, chuỗi, boolean, null, array và dictionary."],
      ["03","Biểu thức và toán tử","Tính toán, so sánh, logic và độ ưu tiên toán tử."],
      ["04","Điều kiện và vòng lặp","if/else, while, for/in, break và continue."],
      ["05","Hàm và đệ quy","Tham số, return, phạm vi lexical và closure."],
      ["06","Struct và xử lý lỗi","Fields, methods, self, try/catch và throw."],
      ["07","Standard Library","Sử dụng math, string, list, json và các module chuẩn."]
    ];
    const body = `<div class="section"><div class="grid">${items.map(x=>`<a class="card" href="/docs"><span class="tag">LESSON ${x[0]}</span><h3 style="margin-top:17px">${x[1]}</h3><p>${x[2]}</p></a>`).join("")}</div><div class="notice">Lộ trình này là mục lục học tập ban đầu. Nội dung bài học chi tiết sẽ được viết và kiểm thử theo từng phần.</div></div>`;
    return shell("Learn", "Học Thangix từng bước", "Lộ trình dành cho người mới bắt đầu, đi từ cú pháp nền tảng đến các cấu trúc nâng cao hiện có.", body);
  }

  function playground() {
    const body = `<section class="section"><div class="notice warning"><strong>Preview — chưa thực thi code.</strong> Giao diện editor đang được dựng ở giai đoạn 1. Nút chạy bị khóa cho đến khi kết nối interpreter Thangix thật với môi trường thực thi được giới hạn.</div><div class="playground"><div class="editor-panel"><div class="panel-head"><span>main.thx</span><span class="tag">EDITOR PREVIEW</span></div><textarea class="editor" spellcheck="false" aria-label="Mã nguồn Thangix" readonly>let language = "Thangix"
fn greet(name) {
    print("Hello, " + name)
}
greet(language)</textarea><div class="panel-head"><span>Thangix source</span><button class="button disabled" disabled>▶ Run (chưa khả dụng)</button></div></div><div class="output-panel"><div class="panel-head"><span>Console</span><span>Chưa chạy</span></div><div class="output-body">Kết quả thực thi sẽ hiển thị tại đây sau khi tích hợp runtime.<br><br><span class="muted">Không có kết quả giả lập được hiển thị.</span></div></div></div></section>`;
    return shell("Developer tools", "Thangix Playground", "Không gian viết và chạy chương trình ngay trên trình duyệt — đang trong giai đoạn tích hợp giao diện.", body);
  }

  function models() {
    const body = `<section class="section"><div class="notice warning"><strong>Trạng thái hiện tại:</strong> Thangix là ngôn ngữ đa mục đích với tree-walk interpreter. Chưa có framework AI/ML, tensor engine, GPU backend hay model runtime tích hợp sẵn.</div><div class="grid"><div class="card"><span class="card-icon">01</span><h3>Model concepts</h3><p>Kiến thức nền về dữ liệu, inference, training và đánh giá mô hình.</p></div><div class="card"><span class="card-icon">02</span><h3>Integration design</h3><p>Thiết kế API adapter khi có backend và thư viện được hỗ trợ.</p></div><div class="card"><span class="card-icon">03</span><h3>Runtime roadmap</h3><p>Đánh giá giới hạn interpreter trước khi đưa tác vụ ML nặng vào runtime.</p></div></div><p class="muted" style="margin-top:22px">Không nên quảng bá khả năng tạo hoặc huấn luyện model trực tiếp trong Thangix trước khi các thành phần đó được triển khai và kiểm thử.</p></section>`;
    return shell("Model development", "Models & AI", "Khu vực định hướng cách sử dụng và tích hợp mô hình. Nội dung sẽ mở rộng theo năng lực runtime thực tế.", body);
  }

  function useCases() {
    const body = `<section class="section"><div class="grid"><div class="card"><span class="card-icon">⌘</span><h3>Automation scripts</h3><p>Tự động hóa tác vụ logic và xử lý dữ liệu trong phạm vi thư viện được hỗ trợ.</p></div><div class="card"><span class="card-icon">▤</span><h3>Learning & algorithms</h3><p>Thực hành biến, vòng lặp, hàm, mảng, dictionary và thuật toán.</p></div><div class="card"><span class="card-icon">{} </span><h3>Structured programs</h3><p>Xây dựng chương trình có hàm, struct, xử lý lỗi và module chuẩn.</p></div></div><div class="notice">Đây là nhóm trường hợp sử dụng phù hợp với năng lực hiện tại, không phải cam kết về hiệu năng hoặc khả năng thay thế ngôn ngữ khác.</div></section>`;
    return shell("Use cases", "Có thể dùng Thangix để làm gì?", "Các hướng sử dụng phù hợp với interpreter và standard library hiện tại.", body);
  }

  function libraries() {
    const modules = [
      ["math","sqrt, floor, ceil, abs, round, min, max, pow","Toán học cơ bản."],
      ["string","upper, lower, trim, split, join, contains, replace","Xử lý chuỗi."],
      ["list","len, push, pop, sort, reverse, contains, index_of, copy","Thao tác mảng."],
      ["random","randint, choice","Giá trị ngẫu nhiên."],
      ["json","stringify, parse","Đọc và ghi JSON."],
      ["time","unix, unix_ms, iso","Thời gian."],
      ["collections","unique, count","Thao tác collection."],
      ["system","name, version, implementation","Thông tin runtime."],
      ["io","print, read_line, read_number","Nhập xuất."],
      ["file","exists, read_text, write_text, append_text","File trong .thangix_data."]
    ];
    const body = `<section class="section"><div class="notice">Các module dưới đây là module chuẩn được đóng gói cùng interpreter. Import module ngoài và tự tạo module .thx chưa được hỗ trợ.</div><div class="grid">${modules.map(m=>`<div class="card"><span class="tag">STANDARD MODULE</span><h3 style="margin-top:14px">${m[0]}</h3><p>${m[2]}</p><p style="margin-top:12px;color:#a9caff;font-family:ui-monospace,monospace;font-size:11px">${m[1]}</p></div>`).join("")}</div><p style="margin-top:22px"><a class="button" href="https://github.com/dea78799-dotcom/Thangix/blob/main/docs/STANDARD_LIBRARY.md" target="_blank" rel="noopener noreferrer">Đọc API standard library ↗</a></p></section>`;
    return shell("Standard library", "Thư viện chuẩn", "Tra cứu module có sẵn và các nhóm hàm được README và tài liệu thư viện công bố.", body);
  }

  function examples() {
    const samples = [
      ["Hello world","let language = \"Thangix\"\nprint(\"Hello from \" + language)"],
      ["Functions","fn add(a, b) {\n    return a + b\n}\nprint(add(10, 20))"],
      ["Loops","for item in [10, 20, 30] {\n    print(item)\n}"],
      ["Standard library","import math\nimport string\nprint(math.sqrt(81))\nprint(string.upper(\"hello\"))"]
    ];
    const body = `<section class="section"><div class="grid">${samples.map((s,i)=>`<div class="card"><span class="tag">EXAMPLE 0${i+1}</span><h3 style="margin-top:14px">${s[0]}</h3>${code(s[1])}</div>`).join("")}</div><p style="margin-top:22px"><a class="button" href="https://github.com/dea78799-dotcom/Thangix/tree/main/examples" target="_blank" rel="noopener noreferrer">Xem toàn bộ examples ↗</a></p></section>`;
    return shell("Code examples", "Ví dụ Thangix", "Các đoạn mã ngắn để đọc và học cú pháp. Chạy ví dụ bằng interpreter từ repository.", body);
  }

  function api() {
    const body = `<section class="section"><div class="article"><h2>Command-line interface</h2><p>Chạy source file và xem phiên bản compiler:</p>${code("python -m thangix path/to/program.thx\npython -m thangix --version")}<h2>Python API</h2><p>Interpreter được triển khai bằng Python. Chi tiết import và API công khai cần tham chiếu trực tiếp source code của đúng phiên bản compiler.</p><h2>Diagnostic families</h2><ul><li><code>E0001–E0003</code>: lexer</li><li><code>E0101–E0114</code>: parser</li><li><code>E2001–E2010</code>, <code>E2099</code>: runtime</li><li><code>E3001–E3009</code>, <code>E3099</code>: standard library</li><li><code>E4001–E4005</code>: CLI source loading</li></ul><div class="notice">Trang này chỉ tổng hợp API CLI và nhóm diagnostics được công bố. Không tự suy diễn API Python chưa xác minh.</div></div></section>`;
    return shell("Reference", "API Reference", "Điểm bắt đầu để tra cứu CLI, diagnostics và các module chuẩn của Thangix.", body);
  }

  function releases() {
    const body = `<section class="section"><div class="card"><span class="tag">CURRENT REPOSITORY README</span><h2 style="font-size:30px;margin:15px 0 5px">Thangix v1.3.0</h2><p>Standard Library v0.1.0</p><p>README hiện tại mô tả lexer, parser, AST và tree-walk interpreter, các cấu trúc ngôn ngữ, module chuẩn và hệ thống diagnostics.</p><a class="button" href="https://github.com/dea78799-dotcom/Thangix/blob/main/CHANGELOG.md" target="_blank" rel="noopener noreferrer">Mở CHANGELOG ↗</a></div><div class="notice warning">Ghi chú đồng bộ: file LANGUAGE_SPECIFICATION.md trong repository vẫn mang nhãn phiên bản v0.10.0. Cần cập nhật và rà soát tài liệu này trước khi công bố bản docs theo version cụ thể.</div></section>`;
    return shell("Changelog", "Releases & updates", "Phiên bản được hiển thị theo README hiện tại của repository. Changelog gốc vẫn là nguồn cập nhật chi tiết.", body);
  }

  function community() {
    const body = `<section class="section"><div class="grid"><a class="card" href="https://github.com/dea78799-dotcom/Thangix/issues" target="_blank" rel="noopener noreferrer"><span class="card-icon">!</span><h3>Báo lỗi</h3><p>Gửi lỗi kèm phiên bản, bước tái hiện và kết quả mong đợi.</p></a><a class="card" href="https://github.com/dea78799-dotcom/Thangix/discussions" target="_blank" rel="noopener noreferrer"><span class="card-icon">◎</span><h3>Thảo luận</h3><p>Đề xuất tính năng và trao đổi về thiết kế ngôn ngữ.</p></a><a class="card" href="https://github.com/dea78799-dotcom/Thangix" target="_blank" rel="noopener noreferrer"><span class="card-icon">⌘</span><h3>Repository</h3><p>Theo dõi source code và tiến trình phát triển.</p></a></div></section>`;
    return shell("Community", "Cộng đồng Thangix", "Các kênh đóng góp hiện tại được liên kết trực tiếp tới GitHub.", body);
  }

  function about() {
    return shell("About", "Về Thangix", "Thangix là một ngôn ngữ lập trình đa mục đích đang trong quá trình phát triển.", `<section class="section article"><h2>Kiến trúc hiện tại</h2><p>Thangix có lexer, parser, AST và tree-walk interpreter được triển khai bằng Python. Đây chưa phải native compiler.</p><h2>Nguyên tắc phát triển</h2><ul><li>Tài liệu phải phản ánh tính năng đã triển khai.</li><li>Import chỉ chấp nhận module chuẩn đáng tin cậy.</li><li>Giới hạn tài nguyên khi thực thi phải được giữ nguyên.</li><li>Thay đổi cần được kiểm thử trước khi phát hành.</li></ul></section>`);
  }

  const renderers = { home, docs, tutorials, playground, models, "use-cases":useCases, libraries, examples, api, releases, community, about };
  function currentPath() {
    const path = window.location.pathname.replace(/\/+$/, "") || "/";
    return pages[path] ? path : "/not-found";
  }
  function render() {
    const path = currentPath();
    const page = pages[path];
    document.title = page ? `${page.title} — Thangix` : "Không tìm thấy — Thangix";
    if (nav) nav.querySelectorAll("a").forEach(a => a.classList.toggle("active", a.getAttribute("href") === path));
    root.innerHTML = page ? renderers[page.section]() : shell("404", "Không tìm thấy trang", "Địa chỉ này chưa có trong website Thangix.", '<section class="section"><a class="button primary" href="/">Về trang chủ</a></section>');
    if (nav) nav.classList.remove("open");
    if (menuButton) menuButton.setAttribute("aria-expanded", "false");
  }

  document.addEventListener("click", event => {
    const link = event.target.closest("a");
    if (!link || link.origin !== window.location.origin || !link.pathname.startsWith("/")) return;
    if (link.target === "_blank" || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (link.hash && link.pathname === window.location.pathname) return;
    event.preventDefault();
    history.pushState({}, "", link.pathname + link.hash);
    render();
    window.scrollTo(0, 0);
  });
  window.addEventListener("popstate", render);
  if (menuButton && nav) menuButton.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(open));
  });
  render();
})();