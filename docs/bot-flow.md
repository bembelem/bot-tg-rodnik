# Диаграммы бота

Карта ответов и экранов, чтобы быстро находить, где какой текст и куда ведет кнопка. Диаграммы в Mermaid, GitHub рисует их сам.
Факты (даты, цены, контакты) лежат в [camp-info.md](camp-info.md).

## 1. Текущий бот в BotMan (@rodnik_ecocamp_bot)

Это то, что пользователи видят сейчас. Новый бот должен покрывать те же вопросы.
Тексты шагов «Сообщение 1», «Сообщение 4» и «Заметка 1» прочитаны только по превью.

```mermaid
flowchart TD
    start([Старт]) --> m1["Сообщение 1<br/>Привет 🤚"]
    m1 -->|Привет!| m2["Сообщение 2<br/>Начну с самых частых вопросов"]
    m2 -->|Когда смены?| m3["Сообщение 3<br/>даты трех смен"]
    m3 -->|далее| m2c["Сообщение 2 копия<br/>А какой второй вопрос?"]
    m2c -->|Сколько стоит?| m6["Сообщение 6<br/>цены и скидки 2026"]
    m6 -->|Есть вопросы| m8["Сообщение 8<br/>контакты директора"]
    m6 -->|Хотим записаться| q1

    subgraph anketa [Анкета, по одному ребенку]
        q1["Фамилия ребенка"] --> q2["Имя ребенка"]
        q2 --> q3["ФИО родителя"]
        q3 --> q4["Телефон"]
        q4 --> q5["Город"]
        q5 --> q6["Был уже в лагере?"]
        q6 --> q7["Смены, можно несколько"]
        q7 --> q8["Возраст на начало смены"]
    end

    q8 --> act[["Действия 1<br/>строка в Google Таблицу<br/>⚠️ интеграция не подключена"]]
    act --> m14["Сообщение 14<br/>Вы записали ребенка ... на ..."]
    m14 -->|Что дальше?| m19["Сообщение 19<br/>новичкам собеседование,<br/>бывалым анкета и взнос"]
    m19 -->|Записать еще одного ребенка| q1
    m19 -->|Есть вопросы| m8
    m19 -.->|Сайт Родника| site[/сайт/]
    m19 -.->|Реквизиты для взноса| pay[/реквизиты/]

    m4["Сообщение 4<br/>Это Лесовичок живет в лесу как дома 🏡, но…"] -->|Почему?| m5["Сообщение 5<br/>что входит в стоимость"]
    m5 -->|Понятно| endnode([конец])

    note["Заметка 1: все данные записи<br/>интегрировать в Google Таблицу"]
```

Что не так в текущем сценарии:
- Заявки не сохраняются: шаг Google Таблиц не подключен.
- Ветка «Сообщение 4 → 5» (почему так стоит) недостижима из основной цепочки, на «Сообщение 4» не ведет ни одна кнопка, которую видно в списке.
- У «Сообщение 5» кнопка «Понятно» никуда не ведет.

## 2. Новый бот: экраны родителя

Callback-данные из `bot/user/kbs.py`, в задаче 01 они переедут в `rodnik/adapters/telegram/`. В MAX экраны те же по смыслу.

```mermaid
stateDiagram-v2
    state "Главное меню" as home
    state "Ближайшие события" as events
    state "Карточка события" as event
    state "Кого записать" as who
    state "Ввод имени участника" as other_name
    state "Подтверждение" as other_confirm
    state "Запись оформлена" as reg_done
    state "Мои дети" as kids
    state "Карточка ребенка" as kid
    state "Удаление ребенка" as kid_delete
    state "Добавление ребенка" as kid_add
    state "Мои записи" as regs
    state "Карточка записи" as reg
    state "Профиль" as profile
    state "Код привязки" as link_code
    state "О лагере" as about
    state "Форма WebApp" as webapp
    state "Админка" as admin

    [*] --> home: /start
    home --> events: events_list
    home --> kids: my_children
    home --> regs: my_registrations
    home --> profile: my_profile
    home --> about: about
    home --> webapp: Записаться на смену
    home --> admin: admin_panel, только админ

    events --> event: event_ID
    event --> who: register_event_ID
    who --> reg_done: reg_child_EVENT_CHILD
    who --> other_name: reg_other_EVENT
    other_name --> other_confirm
    other_confirm --> reg_done: confirm_reg_other
    who --> kid_add: add_child

    kids --> kid: child_detail_ID
    kids --> kid_add: add_child
    kid --> kid_delete: delete_child_ID
    kid_add --> kids: имя, фамилия, дата, пометки

    regs --> reg: reg_detail_ID
    reg --> regs: cancel_reg_ID

    profile --> link_code: Привязать другой мессенджер
    link_code --> [*]: /link КОД в другом мессенджере

    reg_done --> home: home
```

## 3. Новый бот: админка

```mermaid
stateDiagram-v2
    state "Админка" as admin
    state "Статистика" as stats
    state "Управление событиями" as ev_list
    state "Создание события" as ev_create
    state "Карточка события" as ev_card
    state "Участники" as ev_people
    state "Удаление события" as ev_delete
    state "Записи по событиям" as regs_events
    state "Список записей" as regs_list
    state "Карточка записи" as reg_card
    state "Рассылка" as broadcast
    state "Предпросмотр" as preview

    admin --> stats: admin_stats
    admin --> ev_list: admin_events
    admin --> regs_events: admin_registrations
    admin --> broadcast: admin_broadcast

    ev_list --> ev_create: admin_create_event
    ev_create --> ev_list: 8 шагов и подтверждение
    ev_list --> ev_card: admin_event_ID
    ev_card --> ev_card: admin_toggle_event_ID
    ev_card --> ev_people: admin_event_participants_ID
    ev_card --> ev_delete: admin_delete_event_ID

    regs_events --> regs_list: admin_regs_event_ID
    regs_list --> reg_card: admin_reg_detail_ID
    reg_card --> reg_card: confirm, waitlist, cancel

    broadcast --> preview: текст
    preview --> admin: confirm_broadcast
```

## 4. Запись и уведомления в оба мессенджера

```mermaid
sequenceDiagram
    actor P as Родитель (MAX)
    participant A as Адаптер MAX
    participant C as core.services
    participant DB as SQLite
    participant D as core.delivery
    actor Adm as Админ (Telegram и MAX)

    P->>A: Записаться, ребенок Петя
    A->>C: registrations.register(admins)
    C->>DB: проверки: событие, владелец, дубль, места
    C->>DB: insert registration
    C->>DB: deliveries для каждого аккаунта админа
    A-->>P: Запись оформлена
    loop каждые 2 секунды
        D->>DB: неотправленные deliveries
        D->>Adm: send_text в Telegram и в MAX отдельно
    end
    Adm->>C: set_status(confirmed)
    C->>DB: deliveries для всех аккаунтов родителя
    D->>P: Ваша запись подтверждена (и в Telegram, если привязан)
```

## 5. Привязка второго мессенджера

```mermaid
sequenceDiagram
    actor U as Родитель
    participant TG as Telegram
    participant MX as MAX
    participant L as core.linking

    U->>TG: Профиль, Привязать другой мессенджер
    TG->>L: create_code(parent)
    L-->>TG: A1B2C3, действует 10 минут
    U->>MX: /link A1B2C3
    MX->>L: redeem_code(MAX, user_id)
    alt в MAX родителя еще не было
        L-->>MX: LINKED, новый аккаунт привязан
    else в MAX уже был свой профиль
        L->>L: перенос детей и записей, старый профиль удален
        L-->>MX: LINKED
    else код неверный, просрочен или использован
        L-->>MX: INVALID
    end
```

## 6. Модель данных

```mermaid
classDiagram
    class Parent {
        username
        first_name
        last_name
        phone
    }
    class Identity {
        channel: telegram или max
        external_id
    }
    class Child {
        first_name
        last_name
        birth_date
        notes
    }
    class Event {
        title
        start_date, end_date
        price
        max_participants
        age_min, age_max
        is_active
    }
    class Registration {
        status: pending, confirmed, waitlist, cancelled
        participant_name
        comment
    }
    class LinkCode {
        code
        expires_at
    }
    class Delivery {
        channel, external_id
        text
        attempts
        sent_at
    }
    Parent "1" --> "*" Identity
    Parent "1" --> "*" Child
    Parent "1" --> "*" Registration
    Child "1" --> "*" Registration
    Event "1" --> "*" Registration
    Parent "1" --> "*" LinkCode
```
