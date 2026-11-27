# Workroom Agent: формат темы интерфейса (agent-sim-theme, версия 1)

Тема — это JSON, который меняет цвета и шрифты интерфейса Workroom Agent. Она накладывается поверх встроенной светлой или тёмной темы: всё, чего нет в файле, остаётся как в базовой теме (кроме нескольких цветов, которые приложение вычисляет само — см. «Как вычисляются пропущенные цвета»).

## Что вернуть
Только JSON темы, без пояснений вокруг. Пример:

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Night blue",
  "base": "dark",
  "colors": {
    "bg": "#0f1722",
    "sidebar": "#0b111a",
    "panel": "#121b27",
    "card": "#162231",
    "ink": "#e3ebf5",
    "muted": "#93a4b8",
    "subtle": "#5f7085",
    "line": "#24344a",
    "hover": "#1b2a3c",
    "accent": "#5aa9ff",
    "accent-hover": "#7cbcff",
    "accent-soft": "#16324f",
    "on-accent": "#06121f",
    "green": "#7fc8a0",
    "code": "#0b131d"
  },
  "fonts": {
    "ui": "\"Segoe UI\", system-ui, sans-serif",
    "code": "\"JetBrains Mono\", \"Cascadia Code\", Consolas, monospace"
  },
  "composer": {
    "border-focus": "#5aa9ff"
  },
  "tool-call": {
    "error": "#ff6b6b"
  },
  "sidebar": {
    "item-active-bg": "#16324f"
  }
}
```

## Поля
- `format` — всегда `"agent-sim-theme"`.
- `version` — `1`.
- `name` — название темы, до 60 символов. `description` — необязательное описание.
- `base` — `"light"` или `"dark"`: встроенная тема в основе. От неё же зависят системные элементы (полосы прокрутки, поля ввода), поэтому для тёмных цветов берите `"dark"`, для светлых — `"light"`.
- `colors` — общие цвета (таблица ниже). Значения — CSS-цвета: `#rgb`, `#rrggbb`, `#rrggbbaa`, `rgb()`, `rgba()`, `hsl()`, `hsla()` или имя цвета. Любой ключ можно пропустить.
- `fonts` — объект с ключами `ui`, `serif`, `code`: семейства шрифтов через запятую, как в CSS `font-family`. Только шрифты, установленные в системе; последним ставьте общий вид (`sans-serif`, `serif`, `monospace`).
- `font_size` — необязательно: базовый размер текста от 12 до 20 (обычно 15).
- `chat`, `composer`, `tool-call`, `sidebar`, `code-block`, `diff`, `panel` — необязательные блоки для отдельных частей экрана. Ключ, которого нет, берёт значение из цвета в колонке «если не задан».

## Карта экрана
Где на экране какой ключ (слева список чатов, посередине разговор, справа панель):

```text
┌ sidebar ──────────────┬ bg / chat.bg ────────────────────────────────┬ panel ─────────────────────┐
│ group-label           │              ┌ chat.user-message-bg ───────┐ │ header-bg  [tab-active-text]│
│ ▌item-active-bg/-text │              └ user-message-text / -border ┘ │            ▔▔ tab-indicator │
│  item-hover-bg        │ ответ агента: assistant-message-bg / -text   │ diff.added-bg / -marker     │
│                       │   `code-block.inline-*`   chat.link          │ diff.removed-bg / -marker   │
│                       │   ▌chat.quote-border                          │ card (карточки, меню)       │
│                       │   ┌ code-block.bg / text / border ┐           │                             │
│                       │   ┌ tool-call.bg │ name │ … running/done/error┐                            │
│                       │ ┌ composer.bg ── border / border-focus ──────┐│                             │
│                       │ │ placeholder                  [accent ↑]    ││  ↑ = on-accent на accent    │
└───────────────────────┴───────────────────────────────────────────────┴─────────────────────────────┘
```

В приложении то же самое видно вживую: Настройки → Внешний вид → «Свои темы» → предпросмотр с подписями ключей.

## Что на чём лежит
Пары «фон → текст» показывают, какие цвета должны читаться друг на друге. Стрелка → значит «если не задан, берётся из».

| элемент | фон | текст и значки | рамка |
|---|---|---|---|
| окно, лента чата | `chat.bg` → `bg` | `ink` | — |
| список чатов | `sidebar`; текущий `sidebar.item-active-bg` → `hover` | `ink`; текущий `sidebar.item-active-text`; заголовки групп `sidebar.group-label` → `muted` | — |
| сообщение пользователя | `chat.user-message-bg` → `sidebar` | `chat.user-message-text` → `ink` | `chat.user-message-border` → `line` |
| ответ агента | `chat.assistant-message-bg` → нет | `chat.assistant-message-text` → `ink`; ссылки `chat.link` → `accent` | цитата: `chat.quote-border` → `line` |
| код внутри фразы | `code-block.inline-bg` → `code` | `code-block.inline-text` → `ink` | — |
| блок кода | `code-block.bg` → `code` | `code-block.text` → `ink` | `code-block.border` → `line` |
| основная кнопка, кнопка отправки | `accent` (под курсором `accent-hover`) | `on-accent` | `accent` |
| активная вкладка, включённый переключатель | — | `accent` | — |
| выбранный пункт, значок | `accent-soft` | `ink` или `accent` | — |
| поле ввода | `composer.bg` → `card` | `composer.text` → `ink`; подсказка `composer.placeholder` → `subtle` | `composer.border` → `line`; в фокусе `composer.border-focus` |
| карточки, меню, окна | `card` | `ink`, вторичный `muted` | `line` |
| правая панель | `panel`; вкладки `panel.header-bg` → `panel` | `ink`, `muted`; активная вкладка `panel.tab-active-text` → `ink` | `panel.divider` → `line`; под активной вкладкой `panel.tab-indicator` → `accent` |
| вызов инструмента | `tool-call.bg` → `panel` | имя `tool-call.name` → `ink`; вывод `tool-call.output` → `ink` | `tool-call.border` → `line` |
| состояние вызова | — | `tool-call.running` → `accent`, `tool-call.done` → `green`, `tool-call.error` | — |
| изменения в файлах | `diff.added-bg`, `diff.removed-bg` | `diff.added-marker` → `green`, `diff.removed-marker` | — |
| выделенный текст | `selection-bg` → системный | `selection-text` → системный | — |
| фокус с клавиатуры | — | — | контур `focus-ring` → `accent` |

## Как вычисляются пропущенные цвета
- Обычно пропущенный ключ берёт значение из базовой темы или из цвета, указанного стрелкой.
- Если задан `colors.accent`, но не заданы `accent-hover`, `accent-soft` или `on-accent`, приложение вычисляет их из `accent`: `accent-hover` — `accent` с 18% белого (база `dark`) или чёрного (база `light`); `accent-soft` — 20% `accent` на фоне `bg`; `on-accent` остаётся светлым `#fff9ef`, пока его контраст с `accent` не ниже 3:1, иначе становится тёмным `#16130f`.
- Если задан `colors.line`, рамка поля ввода (`composer.border`) идёт за ним, а рамка в фокусе — на полтона темнее.
- `tool-call.error` во встроенных темах — свой цвет `#bf6453`, он не связан с `danger`. В своей теме с `colors.danger` (и без `tool-call.error`) ошибка вызова берёт `danger`.

Пример: только `accent` на тёмной основе

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Cyan",
  "base": "dark",
  "colors": {
    "accent": "#00b8d9"
  }
}
```

Результат: `accent-hover` = `#2ec5e0`, `accent-soft` = `#1e4348`, `on-accent` = `#16130f` (на ярком циане светлая надпись не читалась бы, поэтому стрелка отправки и надпись на кнопке станут тёмными).

Пример: своя `danger`

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Red alert",
  "base": "light",
  "colors": {
    "danger": "#d21f3c"
  }
}
```

Ошибка вызова инструмента станет `#d21f3c`, как и остальные ошибки. Чтобы оставить ей другой цвет, задайте `tool-call.error`.

## Общие цвета (`colors`)
| ключ | что красит | светлая | тёмная |
|---|---|---|---|
| `bg` | фон окна и ленты чата | `#faf9f5` | `#262624` |
| `sidebar` | левая панель со списком чатов | `#f0efea` | `#20201e` |
| `panel` | правая панель (изменения, файлы, браузер) | `#fdfcf9` | `#2b2b28` |
| `card` | карточки, поле ввода, меню и окна | `#fffefa` | `#30302c` |
| `ink` | основной текст | `#302e2b` | `#e8e5dc` |
| `muted` | вторичный текст и подписи | `#85827b` | `#a6a39a` |
| `subtle` | самые бледные подписи, подсказки в полях | `#aaa69d` | `#75736c` |
| `line` | рамки и разделители | `#e5e2d9` | `#414139` |
| `hover` | фон под курсором | `#e8e6de` | `#363630` |
| `accent` | главный цвет: заливка основных кнопок, ссылки, активная вкладка, переключатели | `#be6848` | `#d78e6a` |
| `accent-hover` | accent под курсором | `#ab573a` | `#e6a180` |
| `accent-soft` | бледный фон отмеченного (выбранные пункты, значки) | `#f5e9e0` | `#47372b` |
| `on-accent` | текст и значки поверх заливки accent (надпись на основной кнопке, стрелка отправки) | `#fff9ef` | `#fff9ef` |
| `green` | успех, «готово», добавленные строки | `#648166` | `#9bb59a` |
| `code` | фон кода и блоков кода | `#f0eee7` | `#20201e` |
| `danger` | ошибки, удалённые файлы, опасные кнопки | `#b74d45` | `#b74d45` |
| `warn` | предупреждения, почти полный контекст | `#c8553d` | `#c8553d` |
| `focus-ring` | контур кнопок и ссылок при работе с клавиатуры (по умолчанию = accent) | `#be6848` | `#d78e6a` |
| `selection-bg` | фон текста, выделенного мышью | системный | системный |
| `selection-text` | текст в выделении | системный | системный |

`selection-bg` и `selection-text` по умолчанию системные: выделение выглядит как в остальных программах. Задайте оба, чтобы текст в выделении читался и на фоне чата, и в блоке кода.

## Блоки
### `chat`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `chat.bg` | фон ленты чата | `bg` | `#faf9f5` | `#262624` |
| `chat.user-message-bg` | фон сообщения пользователя | `sidebar` | `#f0efea` | `#20201e` |
| `chat.user-message-text` | текст сообщения пользователя | `ink` | `#302e2b` | `#e8e5dc` |
| `chat.user-message-border` | рамка сообщения пользователя | `line` | `#e5e2d9` | `#414139` |
| `chat.assistant-message-bg` | фон ответа агента | `transparent` | `transparent` | `transparent` |
| `chat.assistant-message-text` | текст ответа агента | `ink` | `#302e2b` | `#e8e5dc` |
| `chat.link` | ссылки в ответах | `accent` | `#be6848` | `#d78e6a` |
| `chat.quote-border` | полоса слева у цитаты | `line` | `#e5e2d9` | `#414139` |

### `composer`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `composer.bg` | фон поля ввода | `card` | `#fffefa` | `#30302c` |
| `composer.text` | текст и курсор в поле ввода | `ink` | `#302e2b` | `#e8e5dc` |
| `composer.border` | рамка поля ввода | `line` | `#d7d3c8` | `#414139` |
| `composer.border-focus` | рамка поля ввода, пока в нём печатают | `border` | `#aaa18e` | `#414139` |
| `composer.placeholder` | подсказка в пустом поле | `subtle` | `#aaa69d` | `#75736c` |

### `tool-call`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `tool-call.bg` | фон карточки вызова инструмента и группы вызовов | `panel` | `#fdfcf9` | `#2b2b28` |
| `tool-call.border` | рамка карточки и линия над выводом | `line` | `#e5e2d9` | `#414139` |
| `tool-call.name` | имя инструмента | `ink` | `#302e2b` | `#e8e5dc` |
| `tool-call.output` | текст вывода инструмента | `ink` | `#302e2b` | `#e8e5dc` |
| `tool-call.running` | состояние «выполняется» | `accent` | `#be6848` | `#d78e6a` |
| `tool-call.done` | состояние «готово» | `green` | `#648166` | `#9bb59a` |
| `tool-call.error` | состояние «ошибка» | свой цвет | `#bf6453` | `#bf6453` |

### `sidebar`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `sidebar.item-hover-bg` | чат под курсором | `hover` | `#e8e6de` | `#363630` |
| `sidebar.item-active-bg` | текущий чат | `hover` | `#e8e6de` | `#363630` |
| `sidebar.item-active-text` | название текущего чата | `ink` | `#302e2b` | `#e8e5dc` |
| `sidebar.group-label` | заголовки групп («Недавние сессии») | `muted` | `#85827b` | `#a6a39a` |

### `code-block`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `code-block.bg` | фон блока кода | `code` | `#f0eee7` | `#20201e` |
| `code-block.text` | текст в блоке кода | `ink` | `#302e2b` | `#e8e5dc` |
| `code-block.border` | рамка блока кода | `line` | `#e5e2d9` | `#414139` |
| `code-block.inline-bg` | фон кода внутри фразы | `code` | `#f0eee7` | `#20201e` |
| `code-block.inline-text` | текст кода внутри фразы | `ink` | `#302e2b` | `#e8e5dc` |

### `diff`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `diff.added-bg` | подложка добавленной строки | свой цвет | `#55875516` | `#55875516` |
| `diff.removed-bg` | подложка удалённой строки | свой цвет | `#bd625b13` | `#bd625b13` |
| `diff.added-marker` | текст добавленной строки и счётчики + | `green` | `#648166` | `#9bb59a` |
| `diff.removed-marker` | текст удалённой строки и счётчики − | свой цвет | `#b86b5c` | `#b86b5c` |

### `panel`
| ключ | что красит | если не задан | светлая | тёмная |
|---|---|---|---|---|
| `panel.header-bg` | фон полосы вкладок правой панели | `panel` | `#fdfcf9` | `#2b2b28` |
| `panel.tab-active-text` | надпись активной вкладки | `ink` | `#302e2b` | `#e8e5dc` |
| `panel.tab-indicator` | линия под активной вкладкой | `accent` | `#be6848` | `#d78e6a` |
| `panel.divider` | граница панели и линия под вкладками | `line` | `#e5e2d9` | `#414139` |

### Фон ответа агента: не задан или `transparent`
У `chat.assistant-message-bg` пропущенное значение и явное `"transparent"` дают одно и то же: ответ без фона и без полей. Любой другой цвет (даже почти прозрачный, например `rgba(0,0,0,0.01)`) включает подложку: отступы 14×18 пикселей и скругление 14 — разговор становится чуть шире по вертикали.

### Наследование: меняется одна деталь
Чтобы подсветить только рамку поля ввода, пока в нём печатают, достаточно одного ключа. Всё остальное, включая обычную рамку поля, остаётся из базовой темы:

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Focus",
  "base": "dark",
  "composer": {
    "border-focus": "#00e5ff"
  }
}
```

## Шрифты (`fonts`)
| ключ | где | по умолчанию |
|---|---|---|
| `ui` | весь интерфейс | `SimUI, "Segoe UI", sans-serif` |
| `serif` | крупные заголовки | `SimSerif, Georgia, serif` |
| `code` | код и имена инструментов | `"Cascadia Code", Consolas, monospace` |

## Как сделать хорошо
- Текст должен читаться: `ink` на `bg`, `card`, `panel`, `sidebar` и `code` — контраст не ниже 4.5:1; `muted` — не ниже 3:1; `on-accent` на `accent` — не ниже 4.5:1.
- `bg`, `sidebar`, `panel` и `card` — близкие оттенки одного тона; `line` и `hover` чуть отличаются от фона.
- Яркие цвета лучше тратить на мелкие детали (рамка в фокусе, состояние вызова, линия активной вкладки), а большие поверхности оставлять спокойными.
- `green`, `danger`, `warn`, `tool-call.error` и `diff` оставьте узнаваемыми: зелёный — добавлено и готово, красный — удалено и ошибка.

## Версии и лишние ключи
| часть формата | с версии Workroom Agent |
|---|---|
| `colors` | 0.3.0 |
| `fonts` | 0.3.0 |
| `font_size` | 0.3.0 |
| `chat` | 0.3.0 |
| `composer` | 0.3.0 |
| `tool-call` | 0.3.0 |
| `sidebar` | 0.3.0 |
| `code-block` | 0.3.0 |
| `diff` | 0.3.0 |
| `panel` | 0.3.0 |

Ключ, которого версия приложения не знает (новый или с опечаткой), не ломает тему: он пропускается, а приложение пишет полный путь и ближайший известный ключ, например: «composer.focus-border: неизвестный ключ, пропущен (возможно, composer.border-focus?)». Неверное значение известного ключа (не цвет, ссылка на шрифт) — ошибка: такую тему приложение не примет и назовёт ключ.

## Нельзя
CSS-код, `url()` и шрифты из интернета.
