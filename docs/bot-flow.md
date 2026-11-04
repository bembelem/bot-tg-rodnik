# Диаграммы бота

Карта ответов и экранов, чтобы быстро находить, где какой текст и куда ведет кнопка. Диаграммы в Mermaid, GitHub рисует их сам.
Факты (даты, цены, контакты) лежат в [camp-info.md](camp-info.md).

## 1. Текущий бот в BotMan (@rodnik_ecocamp_bot)

Это то, что пользователи видят сейчас. Новый бот должен покрывать те же вопросы.
Источник: просмотр опубликованной версии и скриншоты холста BotMan (04.11.2026). Текст «Заметки 1» известен только по превью.

```mermaid
flowchart TD
    start([Старт: /start]) --> m1["Сообщение 1<br/>картинка Лесовичка<br/>Привет 🤚"]
    t1[/"/session, не активен"/] -.-> m3
    t2[/"/signup, не активен"/] -.-> q1
    t3[/"/price, не активен"/] -.-> m6
    t4[/"/rules, не активен"/]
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
    act --> m14["Сообщение 14<br/>Прекрасно, {Никнейм}, вы записали ребенка<br/>{Фамилия} {Имя} на {Смена}"]
    m14 -->|Что дальше?| m19["Сообщение 19<br/>новичкам собеседование,<br/>бывалым анкета и взнос"]
    m19 -->|Записать еще одного ребенка| q1
    m19 -->|Есть вопросы| m8
    m19 -.->|Сайт Родника| site[/сайт/]
    m19 -.->|Реквизиты для взноса| pay[/реквизиты/]

    m4["Сообщение 4<br/>Лесовичок просит Зайку чинить одежку,<br/>а родниковцам так не получится"] -->|Почему?| m5["Сообщение 5<br/>что входит в стоимость"]
    m5 -->|Понятно| endnode([?])

    note["Заметка 1: все данные записи<br/>интегрировать в Google Таблицу"]
```

Куда ведут команды /session, /signup, /price и /rules, на холсте видно не полностью. Стрелки на схеме поставлены по смыслу названий.

### Тексты, которых нет в camp-info.md

- **Сообщение 1** (картинка Лесовичка, подпись): «Я Лесовичок - символ эколагеря Родник и талисман бота.»
- **Сообщение 4**: «Это Лесовичок живет в лесу как дома 🏡, но и мне приходится просить Зайку починить одежку за то, что следы ее спрячу от охотников 🦊. А "родниковцам" так не получится)»
- **Сообщение 14** (картинка Лесовичка): «Прекрасно, {Никнейм} вы записали ребенка {Фамилия ребенка} {Имя ребенка} на {Смена}».

### Настройки вопросов анкеты

| Шаг | Поле BotMan | Тип ответа | Проверка |
|---|---|---|---|
| Фамилия | Фамилия ребенка | текст | «с большой буквы», только подсказка |
| Имя | Имя ребенка | текст | то же |
| ФИО родителя | ФИО родителя | текст | то же |
| Телефон | Телефон | телефон | формат +7 (907) 777 77 77, 1 повтор при ошибке |
| Город | Город | текст | нет |
| Был уже | Был ли уже? | свободный текст, не да/нет | нет |
| Смена | Смена | свободный текст («1 и 2 смена», «не определились») | нет |
| Возраст | Возраст | число | 1 повтор при ошибке |

У каждого вопроса: напоминание через 30 минут, ожидание ответа 1 час. Ветка «не ответил» никуда не ведет.

### Что не так в текущем сценарии

- Сценарий помечен «Без канала»: похоже, он не подключен к боту. Проверить в BotMan, отвечает ли @rodnik_ecocamp_bot.
- Заявки не сохраняются: шаг Google Таблиц не подключен.
- Команды /session, /signup, /price, /rules не работают: триггеры по ключевым словам требуют PRO-тариф.
- «Был уже» и «Смена» принимают свободный текст, их нельзя посчитать или отфильтровать. В новом боте это кнопки: да/нет и выбор смен из списка.
- По списку шагов не видно, какая кнопка ведет на «Сообщение 4». В новом боте этот текст стоит показывать перед «что входит в стоимость».
- Куда ведет «Понятно» в «Сообщении 5», не установлено.

### Кто заполняет анкету

- Анкета написана для родителя: «Вы записали ребенка», «пригласим вас с ребенком на собеседование», «Записать еще одного ребенка».
- Но аккаунт и родитель в ней не связаны: ФИО и телефон родителя спрашиваются в каждой анкете. Поэтому технически ее может заполнить и сам ребенок, и бабушка. Бот принимает заявку, оформление все равно идет после звонка или собеседования.
- Решение для нового бота (сценарий 6 в `docs/spec.md`): заявку может подать кто угодно, в том числе сам подросток, но контакт ответственного взрослого и согласие обязательны. Заявку не от родителя админ подтверждает только после звонка взрослому.

## 2. Новый бот: экраны заявителя

Callback-данные из `rodnik/adapters/telegram/kbs.py`. В MAX экраны те же по смыслу.

```mermaid
stateDiagram-v2
    state "Главное меню" as home
    state "Ближайшие события" as events
    state "Карточка события" as event
    state "Кого записываете" as who
    state "Ребенок из профиля" as pick_child
    state "Имя участника" as name
    state "Возраст, город" as form
    state "Уже был в лагере" as been
    state "Взрослый: Верно?" as guardian_ok
    state "ФИО и телефон взрослого" as guardian
    state "Проверка и согласие" as consent
    state "Заявка принята, что дальше" as reg_done
    state "Мои дети" as kids
    state "Карточка ребенка" as kid
    state "Удаление ребенка" as kid_delete
    state "Добавление ребенка" as kid_add
    state "Мои записи" as regs
    state "Карточка записи" as reg
    state "Профиль" as profile
    state "Код привязки" as link_code
    state "О лагере" as about
    state "Ответ на вопрос" as faq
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
    who --> pick_child: reg_who_guardian
    who --> name: reg_who_participant, reg_who_other
    pick_child --> form: reg_child_ID
    pick_child --> name: reg_manual
    name --> form: текст
    form --> been: число, текст
    been --> guardian_ok: reg_been_yes/no, родитель с телефоном в профиле
    been --> guardian: reg_been_yes/no, остальные
    guardian_ok --> consent: reg_guardian_ok
    guardian_ok --> guardian: reg_guardian_edit
    guardian --> consent: ФИО (или reg_guardian_self), телефон текстом или контактом
    consent --> reg_done: reg_consent
    reg_done --> who: register_event_ID, записать еще одного
    reg_done --> faq: faq_contacts, есть вопросы

    kids --> kid: child_detail_ID
    kids --> kid_add: add_child
    kid --> kid_delete: delete_child_ID
    kid_delete --> kids: confirm_delete_child_ID
    kid_add --> kids: имя, фамилия, дата, пометки

    regs --> reg: reg_detail_ID
    reg --> regs: cancel_reg_ID

    profile --> link_code: link_create
    link_code --> [*]: /link КОД в другом мессенджере

    about --> faq: faq_shifts, faq_prices, faq_included, faq_join, faq_contacts
    faq --> events: events_list, хотим записаться
```

Любой шаг анкеты: «Отмена» (`cancel_fsm`) возвращает в меню. Команды из BotMan: `/session` (смены), `/price` (цены), `/signup` (список смен).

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

    P->>A: Кого записываете, участник, анкета, взрослый, согласие
    A->>C: registrations.register(guardian, submitted_by, consent, admins)
    C->>C: проверки: согласие, взрослый, телефон, возраст
    C->>DB: проверки: событие, владелец, дубль, места
    C->>DB: insert registration
    C->>DB: deliveries для каждого аккаунта админа
    A-->>P: Запись оформлена
    loop каждые 2 секунды
        D->>DB: неотправленные deliveries
        D->>Adm: send_text в Telegram и в MAX отдельно
    end
    Adm->>C: set_status(confirmed)
    C->>DB: deliveries для всех мессенджеров заявителя
    D->>P: Ваша запись подтверждена (и в Telegram, если привязан)
```

## 5. Привязка второго мессенджера

```mermaid
sequenceDiagram
    actor U as Заявитель
    participant TG as Telegram
    participant MX as MAX
    participant L as core.linking

    U->>TG: Профиль, Привязать другой мессенджер
    TG->>L: create_code(account)
    L-->>TG: A1B2C3, действует 10 минут
    U->>MX: /link A1B2C3
    MX->>L: redeem_code(MAX, user_id)
    alt в MAX заявителя еще не было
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
    class Account {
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
        guardian_name, guardian_phone
        submitted_by: guardian, participant, other
        consent_at
        age_at_start, city, first_time
        paid, admin_comment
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
    Account "1" --> "*" Identity
    Account "1" --> "*" Child
    Account "1" --> "*" Registration
    Child "1" --> "*" Registration
    Event "1" --> "*" Registration
    Account "1" --> "*" LinkCode
```
