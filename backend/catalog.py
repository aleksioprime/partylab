from typing import List, Literal, Optional
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, model_validator


class Media(BaseModel):
    kind: Literal["image", "audio", "video"]
    url: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def check_url(self):
        parts = urlsplit(self.url)
        if not (
            parts.scheme in ("https", "http")
            and parts.hostname
            or self.url.startswith(("/quiz-media/", "/uploads/"))
        ):
            raise ValueError("Укажите ссылку на медиафайл")
        return self


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    options: List[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def valid_options(self):
        self.options = [o.strip() for o in self.options]
        if (
            len(self.options) == 1
            or len(set(self.options)) != len(self.options)
            or any(not o or len(o) > 180 for o in self.options)
        ):
            raise ValueError("Укажите от двух до двенадцати разных вариантов")
        return self


class Tile(BaseModel):
    topic: str = Field(min_length=1, max_length=64)
    price: int = Field(ge=1, le=10000)
    prompt: str = Field(min_length=1, max_length=600)
    answer: str = Field(min_length=1, max_length=300)
    mode: Literal["oral", "text", "choice"] = "oral"
    options: list[str] = Field(default_factory=list, max_length=12)
    media: Optional[Media] = None

    @model_validator(mode="after")
    def validate_choice(self):
        if self.mode == "choice":
            question = Question(text="Ответ", options=self.options)
            if len(question.options) < 2 or self.answer not in question.options:
                raise ValueError("Укажите варианты и выберите один из них как эталон")
            self.options = question.options
        return self


class Card(BaseModel):
    prompt: str = Field(min_length=1, max_length=600)
    answer: str = Field(default="", max_length=300)

    kind: Literal["manual", "trial", "quiz", "private", "board", "stock"] = "manual"
    seconds: int = Field(default=0, ge=0, le=3600)
    unit: str = Field(default="раз", min_length=1, max_length=24)
    questions: List[Question] = Field(default_factory=list, max_length=20)
    media: Optional[Media] = None

    tiles: List[Tile] = Field(default_factory=list, max_length=60)
    target: Optional[int] = Field(default=None, ge=-(10**12), le=10**12)
    hints: List[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def configuration(self):
        if self.kind == "board" and (
            not self.tiles
            or len({(t.topic.strip(), t.price) for t in self.tiles}) != len(self.tiles)
        ):
            raise ValueError("Добавьте ячейки с разными сочетаниями темы и цены")
        if self.kind == "stock" and (
            self.target is None
            or not self.hints
            or any(not h.strip() or len(h) > 300 for h in self.hints)
        ):
            raise ValueError("Укажите числовой эталон и подсказки")
        if self.kind == "quiz" and not self.questions:
            raise ValueError("Добавьте вопрос в бланк")
        if self.kind == "trial" and not self.seconds:
            raise ValueError("Укажите длительность испытания")
        if self.kind == "private" and not self.answer.strip():
            raise ValueError("Введите личное задание")
        return self


class Game(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=400)
    rules: str = Field(min_length=1, max_length=4000)
    category: str = Field(min_length=1, max_length=80)
    equipment: str = Field(min_length=1, max_length=180)
    minimum: int = Field(ge=1, le=64)
    maximum: int = Field(ge=1, le=64)
    minutes: int = Field(ge=1, le=600)
    cards: List[Card] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_range(self):
        if self.minimum > self.maximum:
            raise ValueError("Проверьте диапазон игроков")
        return self


def sample(title, category, description, rules, equipment, minutes, cards):
    return Game(
        title=title,
        category=category,
        description=description,
        rules=rules,
        equipment=equipment,
        minutes=minutes,
        minimum=2,
        maximum=16,
        cards=[Card(prompt=p, answer=a) for p, a in cards],
    )


GAMES = [
    sample(
        "Громкий вопрос",
        "Ассоциации",
        "Объясняйте слова своей команде, пока соперники ждут своего хода.",
        "В каждом раунде ведущий по секрету показывает слово объясняющему. Он даёт подсказки без однокоренных слов. За угаданное слово ведущий начисляет балл. Меняйте объясняющего каждый раунд.",
        "Карточки или телефон ведущего",
        15,
        [
            ("Объясните предмет из походного рюкзака", "Компас"),
            ("Объясните сладость", "Карамель"),
            ("Объясните понятие из астрономии", "Орбита"),
        ],
    ),
    sample(
        "Ближе к числу",
        "Викторины",
        "Назовите свою версию числа. Балл получит тот, кто окажется ближе.",
        "Каждый записывает оценку и одновременно показывает её ведущему. Сравните расстояния до эталона. При равенстве каждому из ближайших начислите балл.",
        "Бумага и ручки",
        10,
        [
            ("Сколько минут в неделе?", "10 080"),
            ("Сколько рёбер у куба?", "12"),
            ("Сколько клеток на шахматной доске?", "64"),
        ],
    ),
    sample(
        "НЕИГРЫ",
        "Испытания",
        "Три настольных испытания с бумагой и стаканчиками.",
        "Участники по очереди выполняют задание в одинаковых условиях. Ведущий сравнивает результаты и присуждает балл лучшему. Равный результат даёт общее место.",
        "Стаканчики, бумага, секундомер",
        20,
        [
            ("Постройте самую высокую башню из листа бумаги за минуту.", ""),
            ("Отправьте бумажный самолёт как можно дальше.", ""),
            ("Соберите пирамиду из шести стаканов на скорость.", ""),
        ],
    ),
    sample(
        "ТЕЙБЛ ТАЙМ",
        "На слух",
        "Слушайте короткий ритм и передавайте его по кругу.",
        "Ведущий исполняет ритм, затем участники повторяют по очереди. За точное повторение начисляется балл. Дефис в карточке ведущего означает паузу.",
        "Свободный стол",
        10,
        [
            ("Повторите ритм ведущего", "Хлоп, хлоп — стук"),
            ("Сохраните паузу", "Стук — хлоп — хлоп"),
            ("Повторите всю фразу", "Хлоп, стук, хлоп — стук, стук"),
        ],
    ),
]

LOUD_QUESTIONS = GAMES[0].model_copy(
    update=dict(
        description="Объясняйте вопросы жестами и мимикой. Совпадёт ли ответ команды с вашим?",
        rules=(
            "Распечатайте карточки, разделитесь на команды и договоритесь о времени хода. "
            "В начале хода объясняющий читает вопрос и записывает свой ответ, скрыв его от команды. "
            "Затем он передаёт вопрос жестами и мимикой, а команда называет один общий ответ. "
            "Одновременно откройте оба ответа. За совпавший по смыслу ответ начислите балл. "
            "Передайте ход другой команде. Побеждает команда с наибольшим счётом."
        ),
        equipment="Карточки, бумага, ручки и таймер",
        cards=[
            Card(
                prompt=prompt,
                answer="Сверьте с заранее записанным ответом объясняющего.",
            )
            for prompt in (
                "Какой предмет вы бы взяли, чтобы измерить высоту дерева без лестницы?",
                "Какое блюдо удобнее всего приготовить всей компанией в одной кастрюле?",
                "Какой предмет из кухни мог бы заменить микрофон на сцене?",
                "Какое животное вы бы выбрали талисманом команды, которая всё делает последней?",
                "Что вы первым делом положили бы в чемодан для поездки на Северный полюс?",
                "Что может разбудить весь дом, хотя помещается в карман?",
                "Какой предмет пригодится, если нужно достать ключ из-под дивана?",
                "Что вы принесли бы на пикник, если бы предстояло делить это на восемь человек?",
                "Каким звуком вы позвали бы друга из соседней комнаты?",
                "Какой предмет поможет узнать, куда направляется поезд?",
                "Какой аксессуар лучше всего выдаёт человека, который собрался в бассейн?",
                "Что вы поставили бы на стол, чтобы он перестал качаться?",
                "Что нужно взять в тёмную кладовку, чтобы найти пакет с мукой?",
                "Какую игрушку проще всего изобразить без помощи рук?",
                "Какой предмет вы бы спрятали в ботинке, чтобы вспомнить о нём утром?",
                "Какого персонажа могла бы сыграть кастрюля в немом кино?",
            )
        ],
    )
)

MIXED_GAME = Game(
    title="КВИЗ ПЛИЗ",
    category="Мультимедийный квиз",
    description="Испытание на время и три раунда на наблюдательность, слух и движение.",
    rules="Пройдите испытание. Затем посмотрите или послушайте фрагмент и сдайте бланк с телефона. В командном зачёте отвечает капитан. Ведущий оценивает каждый бланк после закрытия раунда.",
    equipment="Телефоны, экран со звуком, бумага",
    minimum=1,
    maximum=24,
    minutes=15,
    cards=[
        Card(
            kind="trial",
            prompt="Сложите из листа бумаги как можно больше одинаковых складок за 30 секунд.",
            seconds=30,
            unit="складок",
        ),
        Card(
            kind="quiz",
            prompt="Рассмотрите мозаику",
            media=Media(kind="image", url="/quiz-media/mosaic.png"),
            seconds=60,
            questions=[
                Question(
                    text="Сколько треугольников в мозаике?", options=["2", "3", "4"]
                )
            ],
            answer="3",
        ),
        Card(
            kind="quiz",
            prompt="Послушайте ритм",
            media=Media(kind="audio", url="/quiz-media/pulse.wav"),
            seconds=90,
            questions=[Question(text="Сколько ударов прозвучало?")],
            answer="4",
        ),
        Card(
            kind="quiz",
            prompt="Проследите за фишкой",
            media=Media(kind="video", url="/quiz-media/path.mp4"),
            questions=[
                Question(
                    text="В каком направлении двигалась фишка?",
                    options=["По часовой стрелке", "Против часовой стрелки"],
                ),
                Question(text="Какую траекторию описала фишка?"),
            ],
            answer="По часовой стрелке, по кругу",
        ),
    ],
)

FIELD_GAME = Game(
    title="СВОЯ ИГРА",
    category="Игра с кнопкой",
    description="Поле по механике «Своя игра». Выберите тему и цену. Первое нажатие даёт право ответить вслух.",
    rules="Первым выбирает первый участник. Ведущий читает вопрос и открывает кнопку. Верный ответ приносит цену карточки и право выбора. Ошибка снимает её стоимость. Остальные получают ещё одну попытку.",
    equipment="Телефоны и общий экран",
    minimum=2,
    maximum=24,
    minutes=15,
    cards=[
        Card(
            kind="board",
            prompt="Поле вопросов",
            tiles=[
                Tile(topic=t, price=v, prompt=q, answer=a)
                for t, v, q, a in [
                    ("Природа", 100, "Какое дерево даёт жёлуди?", "Дуб"),
                    (
                        "Природа",
                        200,
                        "Как называется оболочка Земли, где встречается жизнь?",
                        "Биосфера",
                    ),
                    (
                        "Музыка",
                        100,
                        "Как называется ансамбль из трёх музыкантов?",
                        "Трио",
                    ),
                    (
                        "Музыка",
                        200,
                        "Каким словом дирижёр обозначает постепенное ускорение?",
                        "Аччелерандо",
                    ),
                    (
                        "Числа",
                        100,
                        "Какое число в квадрате даёт 49 и больше нуля?",
                        "7",
                    ),
                    ("Числа", 200, "Сколько диагоналей у пятиугольника?", "5"),
                ]
            ],
        )
    ],
)
STOCK_GAME = Game(
    title="LockStock",
    category="Торги фишками",
    description="Торги в формате LockStock. Зафиксируйте оценку, слушайте подсказки и решайте, сколько фишек поставить.",
    rules="Каждый начинает со 100 фишек. После закрытия чисел участники розыгрыша вносят по одной фишке. После каждой подсказки проходит круг торгов. Можно пропустить ход при равных ставках, уравнять, повысить или выйти. Банк получает ближайшее число среди оставшихся либо последний участник. При ничьей банк делится поровну, остаток распределяется по порядку входа.",
    equipment="Телефон на игрока или команду",
    minimum=2,
    maximum=24,
    minutes=15,
    cards=[
        Card(
            kind="stock",
            prompt="Сколько минут проходят за 11 суток?",
            target=15840,
            hints=["Больше пятнадцати тысяч.", "В одних сутках 1440 минут."],
        ),
        Card(
            kind="stock",
            prompt="Сколько квадратов всех размеров на обычной шахматной доске?",
            target=204,
            hints=[
                "Учитываются и клетки, и вся доска.",
                "Ответ равен сумме квадратов чисел от 1 до 8.",
            ],
        ),
    ],
)
