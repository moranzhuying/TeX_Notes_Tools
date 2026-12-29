(() => {
  let generation = 0;
  const element = (tag, label) => {
    const node = document.createElement(tag);
    node.textContent = label;
    return node;
  };
  const link = (label, url) => {
    const anchor = element('a', label);
    anchor.href = url;
    anchor.target = '_blank';
    anchor.rel = 'noopener noreferrer';
    anchor.style.cssText = 'color:inherit;text-decoration:underline;margin-right:1em';
    return anchor;
  };
  async function json(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '读取失败');
    return data;
  }
  window.loadUnitContext = async (book, unit) => {
    const id = ++generation;
    const box = document.getElementById('unitContext');
    if (!box) return;
    box.replaceChildren();
    if (!book || !unit) return;
    const query = new URLSearchParams({ book, unit });
    box.append(element('p', '正在定位原书与章节…'));
    try {
      const data = await json(`/unit-context?${query}`);
      if (id !== generation) return;
      const source = data.source;
      box.replaceChildren(element('h3', '原书与章节预览'));
      const where = `印刷页 ${source.printed || '未登记'}　PDF 页 ${source.pages || '未登记'}`;
      box.append(element('p', `${where}　素材 ${source.images} 张`));
      if (source.available) {
        box.append(link('查看原书', `/original-pdf?${query}#page=${source.page}`));
      } else {
        box.append(element('p', '原书或页码不可用，可按下方路径查看素材。'));
      }
      const paths = element('details', '');
      paths.append(
        element('summary', '来源与素材目录'),
        element('pre', `${source.source || '来源未登记'}\n${source.materials}`),
      );
      box.append(paths);
      if (!data.chapter) {
        box.append(element('p', data.reason));
        return;
      }
      const button = element('button', '预览当前章 · XeLaTeX 两遍');
      const status = element('p', data.chapter);
      status.setAttribute('role', 'status');
      box.append(button, status);
      button.onclick = async () => {
        if (!confirm(`为 ${book} / ${data.chapter} 在临时构建目录生成 PDF？`)) return;
        button.disabled = true;
        status.textContent = '隔离编译中…';
        try {
          const result = await json('/chapter-preview', {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'X-Workbench-CSRF': document.querySelector('meta[name=csrf]').content,
            },
            body: JSON.stringify({ book, unit, confirm: true, basis: data.basis }),
          });
          if (generation !== id) return;
          if (result.status === 'passed') {
            status.replaceChildren(
              link('查看章节 PDF', `/chapter-pdf?${query}&preview=${result.preview}`),
              document.createTextNode(
                result.included
                  ? '排版通过，已读取当前正文。数学复核另计。'
                  : '章节排版通过，但未确认当前正文参与本次构建。',
              ),
            );
          } else {
            status.textContent = [
              result.error || '编译未通过',
              ...result.passes.flatMap((pass) => pass.errors),
              result.directory,
            ].join('\n');
          }
        } catch (error) {
          status.textContent = error.message;
        } finally {
          button.disabled = false;
        }
      };
    } catch (error) {
      if (id === generation) {
        box.replaceChildren(element('p', `无法定位当前单元 · ${error.message}`));
      }
    }
  };
})();
