import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { Editor } from '@tiptap/core';
import RichTextEditor from './RichTextEditor';

let mockOptions;
let mockHtml;
const mockEditor = {
  getHTML: () => mockHtml,
  commands: { setContent: jest.fn(html => { mockHtml = html; }) },
  can: () => ({ undo: () => false, redo: () => false }),
  isActive: () => false,
};
jest.mock('@tiptap/react', () => ({
  useEditor: options => { mockOptions = options; return mockEditor; },
  EditorContent: () => <div data-testid="visual-editor" />,
}));
jest.mock('./LinkInserter', () => () => <button type="button">Ссылка</button>);

let container;
let root;
beforeEach(() => {
  mockHtml = '<p>Исходный текст</p>';
  mockEditor.commands.setContent.mockClear();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
});
const mount = (content, onChange = jest.fn()) => act(() => root.render(<RichTextEditor content={content} onChange={onChange} />));
const click = title => act(() => container.querySelector(`button[title="${title}"]`).click());
function source(html) {
  const input = container.querySelector('textarea');
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(input, html);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

it('не предлагает цвет текста и очищает старый HTML при открытии', () => {
  const onChange = jest.fn();
  mount('<p style="color:red;text-align:center">Текст</p>', onChange);
  expect(container.querySelector('button[title="Цвет текста"]')).toBeNull();
  expect(container.querySelector('button[title="Выделение"]')).not.toBeNull();
  expect(mockOptions.extensions.map(extension => extension.name)).not.toContain('color');
  expect(mockOptions.content).not.toContain('color:');
  expect(onChange).toHaveBeenCalledWith('<p style="text-align:center">Текст</p>');
});

it('очищает вставку и выдачу визуального редактора', () => {
  const onChange = jest.fn();
  mount(mockHtml, onChange);
  expect(mockOptions.editorProps.transformPastedHTML('<font color="red"><strong>Вставка</strong></font>')).toBe('<font><strong>Вставка</strong></font>');
  act(() => mockOptions.onUpdate({ editor: { getHTML: () => '<mark style="color:inherit;background-color:yellow">Метка</mark>' } }));
  expect(onChange).toHaveBeenLastCalledWith('<mark style="background-color:yellow">Метка</mark>');
});

it('из исходника выдаёт очищенный HTML и сохраняет фон и ссылку при возврате', () => {
  const onChange = jest.fn();
  mount(mockHtml, onChange);
  click('Редактировать HTML');
  const html = '<p><a href="/people/author" style="color:red">Автор</a><mark style="background-color:gold">Метка</mark></p>';
  source(html);
  expect(onChange).toHaveBeenLastCalledWith('<p><a href="/people/author">Автор</a><mark style="background-color:gold">Метка</mark></p>');
  click('Визуальный редактор');
  expect(mockEditor.commands.setContent).toHaveBeenLastCalledWith('<p><a href="/people/author">Автор</a><mark style="background-color:gold">Метка</mark></p>', { emitUpdate: false });
});

it('при наборе исходника не закрывает незавершённые теги после обновления родителя', () => {
  let published = '';
  const onChange = value => { published = value; };
  mount(mockHtml, onChange);
  click('Редактировать HTML');
  source('<p><span style="color:red">Начало ');
  mount(published, onChange);
  expect(container.querySelector('textarea').value).toBe('<p><span style="color:red">Начало ');
  expect(published).not.toContain('color:red');
});

it('после визуальной правки состава сохраняет шарж, подпись и надстрочную ссылку на источник', () => {
  mount(mockHtml);
  const editor = new Editor({
    extensions: mockOptions.extensions,
    content: '<p class="roster-context"><img src="/media/imported/images/news/nu-normalno.jpeg" alt="Шарж" width="930" height="646"></p><p>Продюсер<sup><a href="/source">[1]</a></sup></p>',
  });
  try {
    editor.commands.insertContentAt(0, '<p>Правка</p>');
    const doc = new DOMParser().parseFromString(editor.getHTML(), 'text/html');
    const image = doc.querySelector('p.roster-context img');
    expect(image).not.toBeNull();
    expect(['src', 'alt', 'width', 'height'].map(key => image.getAttribute(key))).toEqual([
      '/media/imported/images/news/nu-normalno.jpeg', 'Шарж', '930', '646',
    ]);
    expect(doc.querySelector('a[href="/source"] sup, sup a[href="/source"]').textContent).toBe('[1]');
  } finally {
    editor.destroy();
  }
});

it('реальная схема TipTap сохраняет фон таблицы, выделение и ссылку после правки', () => {
  mount(mockHtml);
  const pasted = mockOptions.editorProps.transformPastedHTML('<table class="results-total" style="background:#fed7aa"><tbody><tr><td style="background-color:#fff;color:red"><p><a href="/people/author">Автор</a> <mark data-color="#fef08a" style="background-color:#fef08a">Метка</mark></p></td></tr></tbody></table>');
  const editor = new Editor({ extensions: mockOptions.extensions, content: pasted });
  editor.commands.insertContentAt(0, '<p>Правка</p>');
  const html = editor.getHTML();
  const template = document.createElement('template');
  template.innerHTML = html;
  expect(template.content.querySelector('table').style.background).toBeTruthy();
  expect(template.content.querySelector('table').classList.contains('results-total')).toBe(true);
  expect(template.content.querySelector('td').style.backgroundColor).toBeTruthy();
  expect(template.content.querySelector('a').getAttribute('href')).toBe('/people/author');
  expect(template.content.querySelector('mark').style.backgroundColor).toBeTruthy();
  editor.destroy();
});
