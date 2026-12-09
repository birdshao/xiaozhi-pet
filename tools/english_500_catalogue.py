"""Curated 540-word English picture-audio flashcard curriculum (15 categories, 54 units x 10 words).

Each word specifies:
  - word_en : Display word (Title Case ASCII, <= 22 chars, globally unique across all 540 words)
  - word_zh : Short Simplified Chinese meaning (rendered to 22px bold 1-bit bitmap in KEP1)
  - sub_en  : Short English cue displayed beneath the word on the flashcard (<= 38 ASCII chars)
  - art     : High-res storybook PNG ("img:<relpath>" under assets/english_art/), OpenMoji Black SVG
              hex code (e.g. "1F408"), or composite spec:
                "img:<relpath>"           (high-res 1-bit storybook PNG in assets/english_art/)
                "num:<text>:<dots>"       (giant bold numeral + dot/star count)
                "color:<name>:<hex>"      (iconic object + halftone pattern swatch)
                "shape:<kind>"            (crisp geometric silhouette)
                "math:<sym>:<example>"    (bold math symbol)
  - phrase_en / quiz_en are auto-derived cleanly if omitted, or overridden explicitly.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class WordSpec:
    word_en: str
    word_zh: str
    sub_en: str
    art: str
    phrase_en: str = ""
    quiz_en: str = ""

    def spoken_en(self) -> str:
        if self.phrase_en:
            return self.phrase_en
        return f"{self.word_en}! {self.sub_en}"

    def spoken_quiz(self) -> str:
        if self.quiz_en:
            return self.quiz_en
        return f"Where is the {self.word_en.lower()}?"


@dataclass(frozen=True)
class CategorySpec:
    order: int
    pack_id: str
    slug: str
    title_en: str
    title_zh: str
    cover_art: str
    intro_en: str
    words: tuple[WordSpec, ...]


def _w(word_en: str, word_zh: str, sub_en: str, art: str, *, phrase: str = "", quiz: str = "") -> WordSpec:
    return WordSpec(word_en=word_en, word_zh=word_zh, sub_en=sub_en, art=art, phrase_en=phrase, quiz_en=quiz)


def _v(word_en: str, word_zh: str, sub_en: str, art: str) -> WordSpec:
    """Action verb with natural quiz prompt."""
    return WordSpec(
        word_en=word_en,
        word_zh=word_zh,
        sub_en=sub_en,
        art=art,
        quiz_en=f"Which picture shows {word_en.lower()}?",
    )


def _adj(word_en: str, word_zh: str, sub_en: str, art: str) -> WordSpec:
    """Adjective / feeling with natural quiz prompt."""
    return WordSpec(
        word_en=word_en,
        word_zh=word_zh,
        sub_en=sub_en,
        art=art,
        quiz_en=f"Which one is {word_en.lower()}?",
    )


def _num(word_en: str, word_zh: str, sub_en: str, art: str) -> WordSpec:
    return WordSpec(
        word_en=word_en,
        word_zh=word_zh,
        sub_en=sub_en,
        art=art,
        quiz_en=f"Where is {word_en.lower()}?",
    )


CATEGORIES: tuple[CategorySpec, ...] = (
    # ------------------------------------------------------------------ 1. Animals (80)
    CategorySpec(
        order=1,
        pack_id="01_animals",
        slug="animals",
        title_en="Animals",
        title_zh="动物世界",
        cover_art="img:animals/lion.png",
        intro_en="Animals! Let's meet cute animal friends!",
        words=(
            # Unit 1: Pets & Farm
            _w("Cat", "小猫", "Meow, a cute little cat!", "img:animals/cat.png"),
            _w("Dog", "小狗", "Woof, a friendly puppy dog!", "img:animals/dog.png"),
            _w("Rabbit", "兔子", "Hop hop, a soft rabbit!", "img:animals/rabbit.png"),
            _w("Duck", "鸭子", "Quack quack, little duck!", "img:animals/duck.png"),
            _w("Bird", "小鸟", "Tweet tweet, a singing bird!", "img:animals/bird.png"),
            _w("Fish", "小鱼", "Splash, a swimming fish!", "img:animals/fish.png"),
            _w("Frog", "青蛙", "Ribbit, jumps the frog!", "img:animals/frog.png"),
            _w("Pig", "小猪", "Oink oink, a pink pig!", "img:animals/pig.png"),
            _w("Cow", "奶牛", "Moo, says the big cow!", "img:animals/cow.png"),
            _w("Sheep", "绵羊", "Baa baa, fluffy white sheep!", "img:animals/sheep.png"),
            # Unit 2: Farm & Forest
            _w("Horse", "小马", "Clip clop, runs the horse!", "img:animals/horse.png"),
            _w("Chicken", "小鸡", "Cluck cluck, happy chicken!", "img:animals/chicken.png"),
            _w("Mouse", "老鼠", "Squeak, a tiny mouse!", "img:animals/mouse.png"),
            _w("Turtle", "乌龟", "Slow and steady turtle!", "img:animals/turtle.png"),
            _w("Owl", "猫头鹰", "Hoo hoo, wise little owl!", "img:animals/owl.png"),
            _w("Fox", "狐狸", "A clever fluffy fox!", "img:animals/fox.png"),
            _w("Wolf", "大灰狼", "Awooo, howls the wolf!", "img:animals/wolf.png"),
            _w("Deer", "小鹿", "A gentle forest deer!", "img:animals/deer.png"),
            _w("Bear", "大熊", "A big cuddly bear!", "img:animals/bear.png"),
            _w("Panda", "大熊猫", "Panda loves sweet bamboo!", "img:animals/panda.png"),
            # Unit 3: Zoo & Safari
            _w("Lion", "狮子", "Roar, the brave big lion!", "img:animals/lion.png"),
            _w("Tiger", "老虎", "A striped strong tiger!", "img:animals/tiger.png"),
            _w("Elephant", "大象", "Big ears and a long trunk!", "img:animals/elephant.png"),
            _w("Monkey", "猴子", "Monkey swings in the tree!", "img:animals/monkey.png"),
            _w("Giraffe", "长颈鹿", "A very tall giraffe!", "img:animals/giraffe.png"),
            _w("Zebra", "斑马", "Black and white stripes!", "img:animals/zebra.png"),
            _w("Koala", "考拉", "Sleepy koala hugs a tree!", "img:animals/koala.png"),
            _w("Kangaroo", "袋鼠", "Bounce bounce, kangaroo!", "img:animals/kangaroo.png"),
            _w("Camel", "骆驼", "Camel walks in the desert!", "img:animals/camel.png"),
            _w("Hippo", "河马", "Big hippo loves the river!", "img:animals/hippo.png"),
            # Unit 4: Ocean & Bugs
            _w("Penguin", "企鹅", "Waddle waddle, penguin!", "img:animals/penguin.png"),
            _w("Whale", "鲸鱼", "A giant splashing whale!", "img:animals/whale.png"),
            _w("Dolphin", "海豚", "Smart dolphin jumps high!", "img:animals/dolphin.png"),
            _w("Shark", "鲨鱼", "Fast shark in the deep sea!", "img:animals/shark.png"),
            _w("Octopus", "章鱼", "Eight wiggly octopus arms!", "img:animals/octopus.png"),
            _w("Crab", "螃蟹", "Snip snap, walks the crab!", "img:animals/crab.png"),
            _w("Bee", "蜜蜂", "Buzz buzz, busy little bee!", "img:animals/bee.png"),
            _w("Butterfly", "蝴蝶", "Flutter, pretty butterfly!", "img:animals/butterfly.png"),
            _w("Snail", "蜗牛", "Snail carries a cozy shell!", "img:animals/snail.png"),
            _w("Ladybug", "瓢虫", "Tiny spotted ladybug!", "img:animals/ladybug.png"),
            # Unit 5: Small Pets & Woodland
            _w("Puppy", "小狗狗", "Wag wag, a playful little puppy!", "img:animals/puppy.png"),
            _w("Kitten", "小猫咪", "Purr purr, a tiny soft kitten!", "img:animals/kitten.png"),
            _w("Rooster", "大公鸡", "Cock-a-doodle-doo, wakes the farm!", "img:animals/rooster.png"),
            _w("Chick", "小鸡仔", "Peep peep, fuzzy yellow chick!", "img:animals/chick.png"),
            _w("Goat", "山羊", "Happy goat climbs rocky hills!", "img:animals/goat.png"),
            _w("Donkey", "小毛驴", "Hee-haw, says the gentle donkey!", "img:animals/donkey.png"),
            _w("Goose", "大白鹅", "Honk honk, swims the white goose!", "img:animals/goose.png"),
            _w("Hamster", "仓鼠", "Chubby hamster stuffs its cheeks!", "img:animals/hamster.png"),
            _w("Squirrel", "松鼠", "Bushy tail collects sweet nuts!", "img:animals/squirrel.png"),
            _w("Hedgehog", "刺猬", "Spiky little hedgehog curls up!", "img:animals/hedgehog.png"),
            # Unit 6: Wild & Adventure
            _w("Rhino", "犀牛", "Strong rhino with a sturdy horn!", "img:animals/rhino.png"),
            _w("Cheetah", "猎豹", "Spotted cheetah runs super fast!", "img:animals/cheetah.png"),
            _w("Crocodile", "鳄鱼", "Snap snap, swims the crocodile!", "img:animals/crocodile.png"),
            _w("Gorilla", "大猩猩", "Big gentle gorilla in the jungle!", "img:animals/gorilla.png"),
            _w("Polar Bear", "北极熊", "White polar bear loves the snow!", "img:animals/polar_bear.png"),
            _w("Raccoon", "浣熊", "Clever raccoon wears a cute mask!", "img:animals/raccoon.png"),
            _w("Sloth", "树懒", "Cozy sloth hangs from a branch!", "img:animals/sloth.png"),
            _w("Beaver", "河狸", "Busy beaver builds a river dam!", "img:animals/beaver.png"),
            _w("Bat", "蝙蝠", "Little bat flutters in the night!", "img:animals/bat.png"),
            _w("Llama", "羊驼", "Fluffy llama walks in the hills!", "img:animals/llama.png"),
            # Unit 7: Birds & Dinosaurs
            _w("Dinosaur", "恐龙", "Roar, a friendly giant dinosaur!", "img:animals/dinosaur.png"),
            _w("Parrot", "鹦鹉", "Colorful parrot loves to chat!", "img:animals/parrot.png"),
            _w("Peacock", "孔雀", "Proud peacock fans bright plumes!", "img:animals/peacock.png"),
            _w("Flamingo", "火烈鸟", "Tall flamingo stands on one leg!", "img:animals/flamingo.png"),
            _w("Swan", "天鹅", "Graceful swan glides on the lake!", "img:animals/swan.png"),
            _w("Eagle", "老鹰", "Mighty eagle soars in the sky!", "img:animals/eagle.png"),
            _w("Pigeon", "鸽子", "Coo coo, friendly park pigeon!", "img:animals/pigeon.png"),
            _w("Woodpecker", "啄木鸟", "Tap tap, pecks the woodpecker!", "img:animals/woodpecker.png"),
            _w("Ostrich", "鸵鸟", "Long-legged ostrich sprints fast!", "img:animals/ostrich.png"),
            _w("Pelican", "鹈鹕", "Pelican scoops fish in its pouch!", "img:animals/pelican.png"),
            # Unit 8: Deep Sea & Garden Bugs
            _w("Seal", "海豹", "Playful seal claps its flippers!", "img:animals/seal.png"),
            _w("Walrus", "海象", "Whiskered walrus with long tusks!", "img:animals/walrus.png"),
            _w("Starfish", "海星", "Five-armed starfish by the sea!", "img:animals/starfish.png"),
            _w("Jellyfish", "水母", "Wiggly jellyfish drifts gently!", "img:animals/jellyfish.png"),
            _w("Seahorse", "海马", "Curly-tailed little seahorse!", "img:animals/seahorse.png"),
            _w("Lobster", "大龙虾", "Big red lobster snaps its claws!", "img:animals/lobster.png"),
            _w("Ant", "小蚂蚁", "Tiny ant carries a heavy crumb!", "img:animals/ant.png"),
            _w("Dragonfly", "蜻蜓", "Zippy dragonfly skims the pond!", "img:animals/dragonfly.png"),
            _w("Caterpillar", "毛毛虫", "Wiggle wiggle, fuzzy caterpillar!", "img:animals/caterpillar.png"),
            _w("Firefly", "萤火虫", "Little firefly glows at night!", "img:animals/firefly.png"),
        ),
    ),

    # ------------------------------------------------------------------ 2. Fruits & Veggies (30)
    CategorySpec(
        order=2,
        pack_id="02_fruits_veg",
        slug="fruits_veg",
        title_en="Fruits & Veggies",
        title_zh="水果蔬菜",
        cover_art="1F34E",
        intro_en="Fruits and veggies! Fresh and yummy!",
        words=(
            # Unit 1: Everyday Fruits
            _w("Apple", "苹果", "A sweet crunchy apple!", "1F34E"),
            _w("Banana", "香蕉", "Peel a yummy banana!", "1F34C"),
            _w("Orange", "橙子", "Juicy sweet orange!", "img:upgrades/orange.png"),
            _w("Grapes", "葡萄", "A bunch of juicy grapes!", "1F347"),
            _w("Strawberry", "草莓", "Sweet red strawberry!", "1F353"),
            _w("Watermelon", "西瓜", "Cool summer watermelon!", "1F349"),
            _w("Peach", "桃子", "Soft and sweet peach!", "img:upgrades/peach.png"),
            _w("Pear", "梨子", "Crisp and juicy pear!", "1F350"),
            _w("Cherry", "樱桃", "Two cute little cherries!", "1F352"),
            _w("Lemon", "柠檬", "Tangy yellow lemon!", "1F34B"),
            # Unit 2: Tropical & Berries
            _w("Pineapple", "菠萝", "Sweet spiky pineapple!", "1F34D"),
            _w("Mango", "芒果", "Golden sweet mango!", "img:upgrades/mango.png"),
            _w("Kiwi", "猕猴桃", "Fuzzy green kiwi fruit!", "1F95D"),
            _w("Coconut", "椰子", "Hard shell, sweet coconut!", "1F965"),
            _w("Melon", "哈密瓜", "Round and sweet melon!", "1F348"),
            _w("Blueberry", "蓝莓", "Tiny sweet blueberries!", "1FAD0"),
            _w("Avocado", "牛油果", "Creamy green avocado!", "1F951"),
            _w("Olive", "橄榄", "Little green olive!", "img:upgrades/olive.png"),
            _w("Chestnut", "栗子", "Warm roasted chestnut!", "1F330"),
            _w("Peanut", "花生", "Crunchy little peanut!", "1F95C"),
            # Unit 3: Vegetables
            _w("Tomato", "西红柿", "Plump juicy tomato!", "1F345"),
            _w("Carrot", "胡萝卜", "Crunchy bunny carrot!", "1F955"),
            _w("Corn", "玉米", "Sweet golden corn!", "img:upgrades/corn.png"),
            _w("Potato", "土豆", "Yummy round potato!", "img:upgrades/potato.png"),
            _w("Broccoli", "西兰花", "Tiny green broccoli tree!", "1F966"),
            _w("Cucumber", "黄瓜", "Cool crisp cucumber!", "1F952"),
            _w("Mushroom", "蘑菇", "Little umbrella mushroom!", "1F344"),
            _w("Onion", "洋葱", "Layered round onion!", "1F9C5"),
            _w("Garlic", "大蒜", "Cloves of white garlic!", "1F9C4"),
            _w("Pumpkin", "南瓜", "Big round autumn pumpkin!", "1F383"),
        ),
    ),

    # ------------------------------------------------------------------ 3. Food & Drinks (40)
    CategorySpec(
        order=3,
        pack_id="03_food_drinks",
        slug="food_drinks",
        title_en="Food & Drinks",
        title_zh="美味餐桌",
        cover_art="1F382",
        intro_en="Food and drinks! Time for a yummy meal!",
        words=(
            # Unit 1: Breakfast & Drinks
            _w("Milk", "牛奶", "Drink your healthy milk!", "img:upgrades/milk.png"),
            _w("Water", "清水", "Fresh cool drinking water!", "1F4A7"),
            _w("Juice", "果汁", "Sweet fruit juice box!", "1F9C3"),
            _w("Tea", "热茶", "A warm cup of tea!", "1F375"),
            _w("Bread", "面包", "Warm and soft bread!", "1F35E"),
            _w("Egg", "鸡蛋", "A smooth healthy egg!", "img:upgrades/egg.png"),
            _w("Cheese", "奶酪", "Yummy cheese with holes!", "1F9C0"),
            _w("Butter", "黄油", "Creamy yellow butter!", "img:upgrades/butter.png"),
            _w("Honey", "蜂蜜", "Sweet golden honey pot!", "1F36F"),
            _w("Pancake", "松饼", "Tall stack of pancakes!", "1F95E"),
            # Unit 2: Main Meals
            _w("Rice", "米饭", "A warm bowl of rice!", "1F35A"),
            _w("Noodles", "面条", "Slurp yummy noodles!", "1F35C"),
            _w("Pizza", "披萨", "Cheesy triangle pizza!", "1F355"),
            _w("Burger", "汉堡", "A big stacked burger!", "1F354"),
            _w("Sandwich", "三明治", "Fresh triangle sandwich!", "1F96A"),
            _w("Soup", "热汤", "Warm soup in a pot!", "1F372"),
            _w("Salad", "沙拉", "Crisp green veggie salad!", "1F957"),
            _w("Meat", "肉排", "Tasty cooked meat!", "1F356"),
            _w("Dumpling", "饺子", "Plump folded dumpling!", "1F95F"),
            _w("Sushi", "寿司", "Neat little sushi roll!", "1F363"),
            # Unit 3: Treats & Snacks
            _w("Cake", "蛋糕", "Happy birthday cake!", "1F382"),
            _w("Cookie", "饼干", "Crunchy chocolate cookie!", "1F36A"),
            _w("Ice Cream", "冰淇淋", "Cool sweet ice cream!", "1F366"),
            _w("Candy", "糖果", "Wrapped sweet candy!", "1F36C"),
            _w("Lollipop", "棒棒糖", "Swirly sweet lollipop!", "1F36D"),
            _w("Chocolate", "巧克力", "Rich chocolate bar!", "1F36B"),
            _w("Donut", "甜甜圈", "Round frosted donut!", "1F369"),
            _w("Pie", "果派", "Warm baked fruit pie!", "1F967"),
            _w("Popcorn", "爆米花", "Pop pop, movie popcorn!", "1F37F"),
            _w("Waffle", "华夫饼", "Crisp golden waffle!", "1F9C7"),
            # Unit 4: More Foods & Tableware
            _w("Fries", "薯条", "Crispy french fries!", "1F35F"),
            _w("Hot Dog", "热狗", "Warm bun and sausage!", "1F32D"),
            _w("Taco", "玉米卷", "Crunchy stuffed taco!", "1F32E"),
            _w("Croissant", "牛角包", "Flaky crescent croissant!", "1F950"),
            _w("Pretzel", "椒盐卷饼", "Twisty baked pretzel!", "1F968"),
            _w("Salt", "食盐", "A tiny pinch of salt!", "img:upgrades/salt.png"),
            _w("Spoon", "勺子", "Scoop soup with a spoon!", "1F944"),
            _w("Fork", "叉子", "Pick up food with a fork!", "1F374"),
            _w("Bowl", "碗", "A deep meal bowl!", "1F963"),
            _w("Chopsticks", "筷子", "Two neat chopsticks!", "1F962"),
        ),
    ),

    # ------------------------------------------------------------------ 4. Vehicles (30)
    CategorySpec(
        order=4,
        pack_id="04_vehicles",
        slug="vehicles",
        title_en="Vehicles",
        title_zh="交通出行",
        cover_art="1F697",
        intro_en="Vehicles! Beep beep, let's go on a trip!",
        words=(
            # Unit 1: Road Favorites
            _w("Car", "小汽车", "Beep beep goes the car!", "1F697"),
            _w("Bus", "公交车", "The big bus goes to town!", "1F68C"),
            _w("Taxi", "出租车", "Yellow city taxi cab!", "img:upgrades/taxi.png"),
            _w("Truck", "大卡车", "Strong delivery truck!", "1F69A"),
            _w("Bike", "自行车", "Pedal your happy bike!", "1F6B2"),
            _w("Scooter", "滑板车", "Zip along on a scooter!", "1F6F4"),
            _w("Motorcycle", "摩托车", "Zoom zoom motorcycle!", "1F3CD"),
            _w("Fire Truck", "消防车", "Woo woo, here to help!", "1F692"),
            _w("Ambulance", "救护车", "Fast rescue ambulance!", "1F691"),
            _w("Police Car", "警车", "Flashing blue police car!", "img:upgrades/police_car.png"),
            # Unit 2: Rail, Air & Space
            _w("Train", "火车", "Choo choo goes the train!", "1F686"),
            _w("Metro", "地铁", "Fast underground metro!", "img:upgrades/metro.png"),
            _w("Tram", "电车", "Ding ding goes the tram!", "1F68B"),
            _w("Tractor", "拖拉机", "Big wheels on the farm!", "1F69C"),
            _w("Plane", "飞机", "Flying high in the sky!", "2708"),
            _w("Helicopter", "直升机", "Spinning rotor blades!", "1F681"),
            _w("Rocket", "火箭", "Blast off into space!", "1F680"),
            _w("Hot Balloon", "热气球", "Floating gently in air!", "img:upgrades/hot_balloon.png"),
            _w("Parachute", "降落伞", "Floating safely down!", "1FA82"),
            _w("Cable Car", "缆车", "Gliding over mountains!", "1F6A0"),
            # Unit 3: Water & Traffic
            _w("Boat", "小船", "Rowing on calm water!", "26F5"),
            _w("Ship", "大轮船", "Giant ship on the ocean!", "1F6A2"),
            _w("Canoe", "独木舟", "Paddle a sleek canoe!", "1F6F6"),
            _w("Speedboat", "快艇", "Zipping over the waves!", "1F6A4"),
            _w("Anchor", "船锚", "Heavy anchor holds ships!", "2693"),
            _w("Skateboard", "滑板", "Roll smoothly on wheels!", "1F6F9"),
            _w("Wheel", "车轮", "Round and round it spins!", "1F6DE"),
            _w("Traffic Light", "红绿灯", "Red stop, green go!", "1F6A6"),
            _w("Stop Sign", "停止牌", "Stop and look both ways!", "1F6D1"),
            _w("Map", "地图", "Find the way on a map!", "1F5FA"),
        ),
    ),

    # ------------------------------------------------------------------ 5. Body & People (30)
    CategorySpec(
        order=5,
        pack_id="05_body_face",
        slug="body_face",
        title_en="Body & Family",
        title_zh="身体家人",
        cover_art="1F440",
        intro_en="Body and family! Point to your eyes and nose!",
        words=(
            # Unit 1: Face & Senses
            _w("Eye", "眼睛", "Blink blink, see the world!", "1F441"),
            _w("Ear", "耳朵", "Listen carefully with ears!", "1F442"),
            _w("Nose", "鼻子", "Sniff sniff, smell flowers!", "1F443"),
            _w("Mouth", "嘴巴", "Smile and speak kindly!", "1F444"),
            _w("Tooth", "牙齿", "Brush your shiny teeth!", "1F9B7"),
            _w("Tongue", "舌头", "Taste sweet yummy food!", "1F445"),
            _w("Brain", "大脑", "Think bright clever ideas!", "1F9E0"),
            _w("Heart", "心脏", "Thump thump, loving heart!", "2764"),
            _w("Bone", "骨头", "Strong bones hold us up!", "1F9B4"),
            _w("Muscle", "肌肉", "Flex your strong muscles!", "1F4AA"),
            # Unit 2: Hands & Limbs
            _w("Hand", "小手", "Wave hello with your hand!", "270B"),
            _w("Finger", "手指", "Count with your fingers!", "261D"),
            _w("Thumb", "大拇指", "Thumbs up, great job!", "1F44D"),
            _w("Fist", "拳头", "Bump fists like friends!", "270A"),
            _w("Foot", "小脚", "Stomp stomp, little foot!", "1F9B6"),
            _w("Leg", "腿", "Run and jump with legs!", "1F9B5"),
            _w("Footprint", "脚印", "Steps left in the sand!", "1F463"),
            _w("Lungs", "肺", "Take a deep calm breath!", "1FAC1"),
            _w("Hair", "头发", "Comb your neat soft hair!", "1F487"),
            _w("Beard", "胡子", "Grandpa's cozy beard!", "1F9D4"),
            # Unit 3: Family & Friends
            _w("Baby", "宝宝", "A sweet giggling baby!", "1F476"),
            _w("Boy", "男孩", "A cheerful little boy!", "1F466"),
            _w("Girl", "女孩", "A bright happy girl!", "1F467"),
            _w("Man", "爸爸", "Kind and tall grown-up!", "img:upgrades/man.png"),
            _w("Woman", "妈妈", "Warm and loving mom!", "img:upgrades/woman.png"),
            _w("Grandpa", "爷爷", "Gentle smiling grandpa!", "1F474"),
            _w("Grandma", "奶奶", "Sweet caring grandma!", "1F475"),
            _w("Family", "一家人", "Together with our family!", "1F46A"),
            _w("Friend", "好朋友", "Playing with best friends!", "1F91D"),
            _w("Child", "小朋友", "A curious happy child!", "img:upgrades/child.png"),
        ),
    ),

    # ------------------------------------------------------------------ 6. Clothes (30)
    CategorySpec(
        order=6,
        pack_id="06_clothes",
        slug="clothes",
        title_en="Clothes",
        title_zh="衣帽穿搭",
        cover_art="1F455",
        intro_en="Clothes! Let's get dressed for the day!",
        words=(
            # Unit 1: Everyday Wear
            _w("Hat", "帽子", "Wear a hat in the sun!", "1F452"),
            _w("Cap", "鸭舌帽", "A cool sporty cap!", "1F9E2"),
            _w("T-Shirt", "短袖衫", "Comfy everyday T-shirt!", "1F455"),
            _w("Shirt", "衬衫", "A neat buttoned shirt!", "1F454"),
            _w("Coat", "外套", "Cozy coat for cold wind!", "1F9E5"),
            _w("Dress", "连衣裙", "A pretty twirling dress!", "1F457"),
            _w("Pants", "长裤", "Comfy blue jeans pants!", "1F456"),
            _w("Shorts", "短裤", "Cool shorts for summer!", "1FA73"),
            _w("Socks", "袜子", "Warm socks for your feet!", "1F9E6"),
            _w("Shoe", "鞋子", "Put on your tidy shoes!", "1F45F"),
            # Unit 2: Weather & Footwear
            _w("Boot", "靴子", "Splash in rainy boots!", "1F97E"),
            _w("Sandal", "凉鞋", "Breezy beach sandals!", "1FA74"),
            _w("Scarf", "围巾", "Soft scarf keeps you warm!", "1F9E3"),
            _w("Gloves", "手套", "Warm gloves for snow!", "1F9E4"),
            _w("Glasses", "眼镜", "Clear glasses help us see!", "1F453"),
            _w("Sunglasses", "太阳镜", "Cool shades in bright sun!", "img:upgrades/sunglasses.png"),
            _w("Umbrella", "雨伞", "Open up on rainy days!", "2602"),
            _w("Crown", "皇冠", "A shiny royal crown!", "1F451"),
            _w("Ribbon", "蝴蝶结", "A pretty tied ribbon!", "1F380"),
            _w("Kimono", "和服", "A festive traditional robe!", "1F458"),
            # Unit 3: Bags & Accessories
            _w("Backpack", "双肩包", "Pack your school backpack!", "1F392"),
            _w("Bag", "手提包", "Carry treats in a bag!", "1F45C"),
            _w("Purse", "零钱包", "A tiny coin purse!", "1F45B"),
            _w("Suitcase", "行李箱", "Ready for a fun trip!", "1F9F3"),
            _w("Ring", "戒指", "A sparkling little ring!", "1F48D"),
            _w("Necklace", "项链", "Beads on a pretty string!", "img:upgrades/necklace.png"),
            _w("Watch", "手表", "Check the time on a watch!", "231A"),
            _w("Button", "纽扣", "Round button on a coat!", "img:upgrades/button.png"),
            _w("Safety Pin", "别针", "Clip fabric safely shut!", "1F9F7"),
            _w("Comb", "梳子", "Brush hair smooth and neat!", "1FAAE"),
        ),
    ),

    # ------------------------------------------------------------------ 7. Home & Daily (40)
    CategorySpec(
        order=7,
        pack_id="07_home_daily",
        slug="home_daily",
        title_en="Home & Daily",
        title_zh="温馨家居",
        cover_art="1F3E0",
        intro_en="Home and daily things! Look around our cozy house!",
        words=(
            # Unit 1: Rooms & Furniture
            _w("House", "房子", "Our sweet cozy home!", "1F3E0"),
            _w("Door", "门", "Knock knock, open the door!", "1F6AA"),
            _w("Window", "窗户", "Look out the bright window!", "1FA9F"),
            _w("Bed", "小床", "Rest in your cozy bed!", "1F6CF"),
            _w("Chair", "椅子", "Sit nicely on a chair!", "1FA91"),
            _w("Sofa", "沙发", "Soft sofa for story time!", "1F6CB"),
            _w("Lamp", "台灯", "Turn on the warm lamp!", "1F4A1"),
            _w("Clock", "时钟", "Tick tock goes the clock!", "img:upgrades/clock.png"),
            _w("Mirror", "镜子", "Smile at yourself inside!", "1FA9E"),
            _w("Ladder", "梯子", "Climb safely step by step!", "1FA9C"),
            # Unit 2: Bath & Clean
            _w("Bathtub", "浴缸", "Splash in a bubble bath!", "1F6C1"),
            _w("Shower", "淋浴", "Warm rain from the shower!", "1F6BF"),
            _w("Toilet", "马桶", "Flush and wash your hands!", "1F6BD"),
            _w("Soap", "香皂", "Bubbly clean hand soap!", "1F9FC"),
            _w("Toothbrush", "牙刷", "Brush morning and night!", "1FAA5"),
            _w("Sponge", "海绵", "Squishy cleaning sponge!", "1F9FD"),
            _w("Broom", "扫帚", "Sweep the floor tidy!", "1F9F9"),
            _w("Basket", "篮子", "Carry toys in a basket!", "1F9FA"),
            _w("Bucket", "水桶", "Fill the bucket with water!", "1FAA3"),
            _w("Trash Can", "垃圾桶", "Put wrappers inside neatly!", "1F5D1"),
            # Unit 3: Kitchen & Tools
            _w("Cup", "杯子", "Sip warm water from a cup!", "2615"),
            _w("Teapot", "茶壶", "Pour tea from the spout!", "1FAD6"),
            _w("Bottle", "奶瓶", "A baby milk bottle!", "1F37C"),
            _w("Knife", "厨刀", "Careful, sharp kitchen knife!", "1F52A"),
            _w("Pan", "平底锅", "Sizzle eggs in a pan!", "1F373"),
            _w("Key", "钥匙", "Turn the key to unlock!", "1F511"),
            _w("Lock", "锁头", "Click, safely locked shut!", "1F512"),
            _w("Box", "纸箱", "A big cardboard box!", "1F4E6"),
            _w("Hammer", "锤子", "Tap tap goes the hammer!", "1F528"),
            _w("Wrench", "扳手", "Fix bolts with a wrench!", "1F527"),
            # Unit 4: Electronics & Cozy Toys
            _w("Phone", "手机", "Ring ring, say hello!", "1F4F1"),
            _w("Television", "电视", "Watch cartoons together!", "1F4FA"),
            _w("Computer", "电脑", "Type and learn on screen!", "1F4BB"),
            _w("Camera", "照相机", "Click, take a happy photo!", "1F4F7"),
            _w("Flashlight", "手电筒", "Shine light in the dark!", "1F526"),
            _w("Battery", "电池", "Full power to run toys!", "1F50B"),
            _w("Candle", "蜡烛", "Make a birthday wish!", "1F56F"),
            _w("Teddy Bear", "泰迪熊", "Soft bedtime teddy bear!", "1F9F8"),
            _w("Gift", "礼物", "A wrapped surprise gift!", "1F381"),
            _w("Balloon", "气球", "Floating party balloon!", "1F388"),
        ),
    ),

    # ------------------------------------------------------------------ 8. Nature & Space (40)
    CategorySpec(
        order=8,
        pack_id="08_nature_space",
        slug="nature_space",
        title_en="Nature & Space",
        title_zh="自然天地",
        cover_art="2600",
        intro_en="Nature and space! Look at the sun, trees, and stars!",
        words=(
            # Unit 1: Sky & Weather
            _w("Sun", "太阳", "Good morning, bright sun!", "2600"),
            _w("Moon", "月亮", "Good night, sleepy moon!", "1F319"),
            _w("Star", "星星", "Twinkle twinkle little star!", "2B50"),
            _w("Cloud", "云朵", "Fluffy cloud in the sky!", "2601"),
            _w("Rain", "下雨", "Pitter patter falls rain!", "1F327"),
            _w("Snow", "雪花", "Soft winter snowflakes!", "2744"),
            _w("Rainbow", "彩虹", "Colorful arch after rain!", "1F308"),
            _w("Wind", "微风", "Whoosh blows the cool wind!", "1F32C"),
            _w("Lightning", "闪电", "Bright flash in a storm!", "26A1"),
            _w("Tornado", "龙卷风", "A spinning swirl of wind!", "1F32A"),
            # Unit 2: Plants & Flowers
            _w("Tree", "大树", "Tall shady leafy tree!", "1F333"),
            _w("Pine Tree", "松树", "Green pine all year round!", "1F332"),
            _w("Palm Tree", "椰子树", "Sunny beach palm tree!", "1F334"),
            _w("Leaf", "树叶", "Fresh green leaf on twigs!", "1F343"),
            _w("Flower", "花朵", "A sweet blooming flower!", "1F33C"),
            _w("Rose", "玫瑰", "A fragrant garden rose!", "1F339"),
            _w("Tulip", "郁金香", "Bright spring tulip!", "1F337"),
            _w("Sunflower", "向日葵", "Faces the warm bright sun!", "1F33B"),
            _w("Cactus", "仙人掌", "Prickly desert cactus!", "1F335"),
            _w("Sprout", "嫩芽", "A tiny plant growing up!", "1F331"),
            # Unit 3: Land & Sea
            _w("Mountain", "高山", "Tall snowy mountain peak!", "26F0"),
            _w("Volcano", "火山", "A fiery smoking volcano!", "1F30B"),
            _w("Island", "海岛", "Little island in the sea!", "1F3DD"),
            _w("Beach", "海滩", "Warm sand by the ocean!", "1F3D6"),
            _w("Desert", "沙漠", "Dry sunny sandy desert!", "1F3DC"),
            _w("Ocean Wave", "海浪", "Splashy curling sea wave!", "1F30A"),
            _w("Fire", "火焰", "Warm glowing campfire!", "1F525"),
            _w("Rock", "石头", "A smooth sturdy rock!", "img:upgrades/rock.png"),
            _w("Wood", "木头", "Logs cut from fallen trees!", "1FAB5"),
            _w("Shell", "贝壳", "Pretty spiral sea shell!", "1F41A"),
            # Unit 4: Wild & Space
            _w("Feather", "羽毛", "Light soft bird feather!", "1FAB6"),
            _w("Nest", "鸟窝", "Cozy home for baby birds!", "img:upgrades/nest.png"),
            _w("Snowman", "雪人", "A smiling winter snowman!", "2603"),
            _w("Earth", "地球", "Our blue and green planet!", "1F30D"),
            _w("Planet", "行星", "Saturn has bright rings!", "1FA90"),
            _w("Comet", "彗星", "Zooming star with a tail!", "2604"),
            _w("Sunrise", "日出", "Sun wakes up each morning!", "1F305"),
            _w("Night", "夜晚", "Starry dark bedtime sky!", "1F303"),
            _w("Tent", "帐篷", "Cozy camping tent!", "img:upgrades/tent.png"),
            _w("Compass", "指南针", "Points north to guide us!", "1F9ED"),
        ),
    ),

    # ------------------------------------------------------------------ 9. Colors & Shapes (30)
    CategorySpec(
        order=9,
        pack_id="09_colors_shapes",
        slug="colors_shapes",
        title_en="Colors & Shapes",
        title_zh="颜色形状",
        cover_art="1F3A8",
        intro_en="Colors and shapes! Discover bright colors and fun shapes!",
        words=(
            # Unit 1: Primary & Bright Colors (iconic object + bold halftone badge)
            _adj("Red", "红色", "Red like a sweet apple!", "color:RED:1F34E"),
            _adj("Yellow", "黄色", "Yellow like the sunny sun!", "color:YLW:2600"),
            _adj("Blue", "蓝色", "Blue like the ocean whale!", "color:BLU:1F40B"),
            _adj("Green", "绿色", "Green like a fresh leaf!", "color:GRN:1F343"),
            _adj("Orange Color", "橙色", "Orange like a juicy carrot!", "color:ORG:1F955"),
            _adj("Purple", "紫色", "Purple like sweet grapes!", "color:PRP:1F347"),
            _adj("Pink", "粉色", "Pink like a cute piglet!", "color:PNK:1F437"),
            _adj("Brown", "棕色", "Brown like a cuddly bear!", "color:BRN:1F43B"),
            _adj("Black", "黑色", "Black like a night cat!", "color:BLK:1F408"),
            _adj("White", "白色", "White like fluffy snow!", "color:WHT:2603"),
            # Unit 2: More Colors & Basic Shapes
            _adj("Gray", "灰色", "Gray like a big elephant!", "color:GRY:1F418"),
            _adj("Gold", "金色", "Gold like a bright crown!", "color:GLD:1F451"),
            _adj("Silver", "银色", "Silver like a shiny spoon!", "color:SLV:1F944"),
            _w("Circle", "圆形", "Round and round like a wheel!", "shape:circle"),
            _w("Square", "正方形", "Four neat equal sides!", "shape:square"),
            _w("Triangle", "三角形", "Three sharp pointy corners!", "shape:triangle"),
            _w("Rectangle", "长方形", "Long like a story book!", "shape:rectangle"),
            _w("Oval", "椭圆形", "Smooth like a little egg!", "shape:oval"),
            _w("Diamond", "菱形", "Shaped like a flying kite!", "shape:diamond"),
            _w("Star Shape", "五角星", "Five bright pointy tips!", "shape:star"),
            # Unit 3: Fun Shapes & Symbols
            _w("Heart Shape", "心形", "A loving curved heart!", "shape:heart"),
            _w("Cube", "立方体", "A solid 3D toy block!", "1F9CA"),
            _w("Spiral", "螺旋形", "Twirling round and round!", "1F300"),
            _w("Cross", "十字形", "Two lines crossing neatly!", "shape:cross"),
            _w("Arrow", "箭头", "Points the way to go!", "27A1"),
            _w("Ring Shape", "圆环", "A circle with a hole!", "shape:ring"),
            _w("Crescent", "月牙形", "Curved like a slim moon!", "shape:crescent"),
            _w("Hexagon", "六边形", "Six sides like honeycomb!", "shape:hexagon"),
            _w("Flag", "小旗子", "Waving proudly in wind!", "1F6A9"),
            _w("Checkmark", "对勾", "All done, great work!", "2714"),
        ),
    ),

    # ------------------------------------------------------------------ 10. Numbers & Time (30)
    CategorySpec(
        order=10,
        pack_id="10_numbers_time",
        slug="numbers_time",
        title_en="Numbers & Time",
        title_zh="数字时间",
        cover_art="num:123:3",
        intro_en="Numbers and time! Let's count together, one two three!",
        words=(
            # Unit 1: 0 to 9
            _num("Zero", "数字零", "Zero means none at all!", "num:0:0"),
            _num("One", "数字一", "Count with me, one!", "num:1:1"),
            _num("Two", "数字二", "Count with me, one, two!", "num:2:2"),
            _num("Three", "数字三", "One, two, three stars!", "num:3:3"),
            _num("Four", "数字四", "Four bright little stars!", "num:4:4"),
            _num("Five", "数字五", "High five, five stars!", "num:5:5"),
            _num("Six", "数字六", "Count up to six!", "num:6:6"),
            _num("Seven", "数字七", "Seven days in a week!", "num:7:7"),
            _num("Eight", "数字八", "Eight legs on an octopus!", "num:8:8"),
            _num("Nine", "数字九", "Almost ten, number nine!", "num:9:9"),
            # Unit 2: Big Numbers & Math
            _num("Ten", "数字十", "Ten fingers on two hands!", "num:10:10"),
            _num("Eleven", "十一", "Ten and one make eleven!", "num:11:0"),
            _num("Twelve", "十二", "Twelve hours on a clock!", "num:12:0"),
            _num("Twenty", "二十", "Two tens make twenty!", "num:20:0"),
            _num("Hundred", "一百", "One big hundred, hooray!", "1F4AF"),
            _num("First", "第一名", "Gold medal for first!", "1F947"),
            _num("Second", "第二名", "Silver medal for second!", "1F948"),
            _num("Third", "第三名", "Bronze medal for third!", "1F949"),
            _w("Plus", "加号", "Put numbers together!", "2795"),
            _w("Minus", "减号", "Take a few away!", "2796"),
            # Unit 3: Time & Calendar
            _w("Calendar", "日历", "Mark each special day!", "1F4C5"),
            _w("Hourglass", "沙漏", "Sand trickles down slowly!", "23F3"),
            _w("Alarm", "闹钟", "Ring ring, wake up now!", "23F0"),
            _w("Stopwatch", "秒表", "Ready, set, race fast!", "23F1"),
            _w("Morning", "早晨", "Bright sun starts the day!", "img:upgrades/morning.png"),
            _w("Noon", "中午", "Sun high at lunch time!", "img:upgrades/noon.png"),
            _w("Evening", "傍晚", "Orange sky before night!", "img:upgrades/evening.png"),
            _w("Birthday", "生日", "Blow out birthday candles!", "1F389"),
            _w("Half", "一半", "Split evenly in two!", "shape:half"),
            _w("Pair", "一对", "Two things that match!", "img:upgrades/pair.png"),
        ),
    ),

    # ------------------------------------------------------------------ 11. Actions & Verbs (40)
    CategorySpec(
        order=11,
        pack_id="11_actions",
        slug="actions",
        title_en="Actions",
        title_zh="开心动作",
        cover_art="1F3C3",
        intro_en="Actions! Move your body and act along!",
        words=(
            # Unit 1: Moving
            _v("Walk", "走路", "Walk step by step!", "1F6B6"),
            _v("Run", "跑步", "Run fast on the track!", "1F3C3"),
            _v("Jump", "跳跃", "Jump up high in the air!", "img:upgrades/jump.png"),
            _v("Dance", "跳舞", "Dance to happy music!", "1F483"),
            _v("Swim", "游泳", "Splash and swim along!", "1F3CA"),
            _v("Climb", "攀爬", "Climb up carefully!", "img:upgrades/climb.png"),
            _v("Ride", "骑车", "Ride a bike outside!", "1F6B4"),
            _v("Fly", "飞翔", "Soar high like a bird!", "1F54A"),
            _v("Sit", "坐下", "Sit quietly on a chair!", "img:upgrades/sit.png"),
            _v("Stand", "站立", "Stand up tall and proud!", "1F9CD"),
            # Unit 2: Daily Routines
            _v("Sleep", "睡觉", "Close eyes and sleep well!", "1F634"),
            _v("Wake", "起床", "Stretch and wake up bright!", "1F971"),
            _v("Eat", "吃东西", "Chew your yummy food!", "1F60B"),
            _v("Drink", "喝水", "Take a fresh cool sip!", "1F964"),
            _v("Cook", "做饭", "Stir a tasty warm meal!", "1F373"),
            _v("Wash", "洗手", "Wash hands with bubbles!", "1F9FC"),
            _v("Brush", "刷牙", "Brush up and down cleanly!", "1FAA5"),
            _v("Read", "看书", "Open a fun story book!", "1F4D6"),
            _v("Write", "写字", "Write neatly with a pen!", "270D"),
            _v("Draw", "画画", "Draw a colorful picture!", "1F58D"),
            # Unit 3: Expressing
            _v("Sing", "唱歌", "Sing a sweet happy song!", "1F3A4"),
            _v("Listen", "倾听", "Cup your ear and listen!", "1F442"),
            _v("Speak", "说话", "Speak clearly and kindly!", "1F5E3"),
            _v("Look", "观看", "Look closely all around!", "1F440"),
            _v("Laugh", "大笑", "Haha, laugh with joy!", "1F606"),
            _v("Cry", "哭泣", "Wipe away little tears!", "1F622"),
            _v("Kiss", "亲亲", "Send a sweet little kiss!", "1F618"),
            _v("Hug", "拥抱", "Give a warm big hug!", "img:upgrades/hug.png"),
            _v("Clap", "拍手", "Clap your hands together!", "1F44F"),
            _v("Wave", "挥手", "Wave hello and goodbye!", "1F44B"),
            # Unit 4: Playing & Helping
            _v("Point", "指一指", "Point right at the answer!", "1F449"),
            _v("Throw", "投掷", "Toss the ball gently!", "img:upgrades/throw.png"),
            _v("Kick", "踢球", "Kick the soccer ball!", "img:upgrades/kick.png"),
            _v("Cut", "剪纸", "Snip paper with scissors!", "2702"),
            _v("Build", "搭建", "Stack blocks up high!", "1F9F1"),
            _v("Think", "思考", "Hmm, think of an answer!", "1F914"),
            _v("Plant", "种植", "Water a growing seed!", "1F331"),
            _v("Clean", "打扫", "Tidy up the playroom!", "1F9F9"),
            _v("Open", "打开", "Open the box to peek!", "img:upgrades/open.png"),
            _v("Play", "玩耍", "Have fun playing games!", "1F3AE"),
        ),
    ),

    # ------------------------------------------------------------------ 12. Feelings & Opposites (30)
    CategorySpec(
        order=12,
        pack_id="12_feelings",
        slug="feelings",
        title_en="Feelings & More",
        title_zh="心情反义",
        cover_art="1F604",
        intro_en="Feelings and opposites! Happy or sleepy, hot or cold!",
        words=(
            # Unit 1: Feelings
            _adj("Happy", "开心", "Big bright smiling face!", "1F604"),
            _adj("Sad", "难过", "A little frown and sigh!", "1F61E"),
            _adj("Angry", "生气", "Take a breath to calm down!", "1F620"),
            _adj("Scared", "害怕", "It's okay, I am with you!", "1F628"),
            _adj("Surprised", "惊讶", "Whoa, what a big surprise!", "1F632"),
            _adj("Sleepy", "困倦", "Yawn, time for a nap!", "img:upgrades/sleepy.png"),
            _adj("Shy", "害羞", "Rosy cheeks, feeling shy!", "img:upgrades/shy.png"),
            _adj("Proud", "骄傲", "Yay, I did it myself!", "1F60E"),
            _adj("Silly", "调皮", "Making a funny silly face!", "1F61C"),
            _adj("Loved", "被爱", "Wrapped in warm hearts!", "1F970"),
            # Unit 2: Hot/Cold, Big/Small, Fast/Slow
            _adj("Hot", "热", "Hot like summer sunshine!", "1F975"),
            _adj("Cold", "冷", "Brrr, chilly icy cold!", "img:upgrades/cold.png"),
            _adj("Big", "大", "Big like a giant elephant!", "1F418"),
            _adj("Small", "小", "Small like a tiny ant!", "1F41C"),
            _adj("Tall", "高", "Tall like a long giraffe!", "1F992"),
            _adj("Short", "矮", "Short like a little turtle!", "1F422"),
            _adj("Fast", "快", "Fast like a zooming rocket!", "1F680"),
            _adj("Slow", "慢", "Slow like a cozy snail!", "1F40C"),
            _adj("Heavy", "重", "Heavy like an iron weight!", "1F3CB"),
            _adj("Light", "轻", "Light like a soft feather!", "1FAB6"),
            # Unit 3: Everyday Opposites
            _adj("Quiet", "安静", "Shhh, whisper softly!", "1F92B"),
            _adj("Loud", "大声", "Loud megaphone sound!", "1F4E2"),
            _adj("Bright", "明亮", "Shining bright and clear!", "1F506"),
            _adj("Dark", "黑暗", "Cozy starry dark night!", "img:upgrades/dark.png"),
            _adj("Wet", "湿润", "Splashing water drops!", "1F4A6"),
            _adj("Dry", "干燥", "Warm dry sunny desert!", "1F3DC"),
            _adj("Strong", "强壮", "Strong muscles, lift high!", "1F4AA"),
            _adj("Sweet", "香甜", "Sweet like honey and cake!", "1F36F"),
            _adj("Full", "满的", "Battery full to the top!", "img:upgrades/full.png"),
            _adj("Empty", "空的", "Time to charge back up!", "img:upgrades/empty.png"),
        ),
    ),

    # ------------------------------------------------------------------ 13. School & Art (30)
    CategorySpec(
        order=13,
        pack_id="13_school_art",
        slug="school_art",
        title_en="School & Art",
        title_zh="学校文具",
        cover_art="1F4DA",
        intro_en="School and art! Let's read, draw, and explore!",
        words=(
            # Unit 1: Books & Writing
            _w("Book", "书本", "Open a colorful story book!", "1F4D6"),
            _w("Notebook", "笔记本", "Write notes on clean pages!", "1F4D3"),
            _w("Pencil", "铅笔", "Sharpen your wooden pencil!", "270F"),
            _w("Pen", "钢笔", "Smooth ink fountain pen!", "1F58A"),
            _w("Crayon", "蜡笔", "Color bright with crayons!", "1F58D"),
            _w("Paintbrush", "画笔", "Dip in paint and swirl!", "1F58C"),
            _w("Palette", "调色盘", "Mix pretty paint colors!", "1F3A8"),
            _w("Ruler", "直尺", "Measure straight and neat!", "1F4CF"),
            _w("Scissors", "剪刀", "Cut shapes safely!", "2702"),
            _w("Paperclip", "回形针", "Hold papers neatly together!", "1F4CE"),
            # Unit 2: Desk & Craft
            _w("Pushpin", "图钉", "Pin art up on the board!", "1F4CC"),
            _w("Folder", "文件夹", "Keep drawings inside safe!", "1F4C1"),
            _w("Clipboard", "写字板", "Clip a checklist on top!", "1F4CB"),
            _w("Page", "书页", "Turn to the next page!", "1F4C4"),
            _w("Envelope", "信封", "Seal a letter for a friend!", "2709"),
            _w("Mailbox", "信箱", "Check if mail arrived!", "1F4EB"),
            _w("Newspaper", "报纸", "Read the morning news!", "1F4F0"),
            _w("Ticket", "门票", "Show your ticket to enter!", "1F3AB"),
            _w("Bookmark", "书签", "Save your place to read!", "img:upgrades/bookmark.png"),
            _w("Label", "标签", "Write your name on a tag!", "1F3F7"),
            # Unit 3: Science & Awards
            _w("Globe", "地球仪", "Spin the whole wide world!", "1F310"),
            _w("Abacus", "算盘", "Slide beads to count!", "1F9EE"),
            _w("Magnet", "磁铁", "Pulls metal clips right in!", "1F9F2"),
            _w("Microscope", "显微镜", "See tiny hidden wonders!", "1F52C"),
            _w("Telescope", "望远镜", "Look up at distant stars!", "1F52D"),
            _w("Magnifier", "放大镜", "Zoom in to find clues!", "1F50D"),
            _w("Bell", "铃铛", "Ding dong, class begins!", "1F514"),
            _w("Trophy", "奖杯", "A shining winner's cup!", "1F3C6"),
            _w("Medal", "奖牌", "Proud medal around your neck!", "1F3C5"),
            _w("Grad Cap", "博士帽", "Smart learner graduation hat!", "img:upgrades/grad_cap.png"),
        ),
    ),

    # ------------------------------------------------------------------ 14. Sports & Music (30)
    CategorySpec(
        order=14,
        pack_id="14_sports_music",
        slug="sports_music",
        title_en="Sports & Music",
        title_zh="运动音乐",
        cover_art="26BD",
        intro_en="Sports and music! Kick the ball and play a beat!",
        words=(
            # Unit 1: Ball Sports
            _w("Soccer", "足球", "Goal! Kick the soccer ball!", "26BD"),
            _w("Basketball", "篮球", "Bounce and shoot the hoop!", "1F3C0"),
            _w("Baseball", "棒球", "Swing the bat and hit!", "26BE"),
            _w("Tennis", "网球", "Hit over the net, pop!", "img:upgrades/tennis.png"),
            _w("Volleyball", "排球", "Bump and set up high!", "1F3D0"),
            _w("Football", "橄榄球", "Throw a long spiral pass!", "1F3C8"),
            _w("Bowling", "保龄球", "Roll and knock down pins!", "1F3B3"),
            _w("Badminton", "羽毛球", "Tap the shuttlecock high!", "1F3F8"),
            _w("Ping Pong", "乒乓球", "Quick ping pong back and forth!", "1F3D3"),
            _w("Golf", "高尔夫", "Tap the ball into the hole!", "26F3"),
            # Unit 2: Outdoor Fun & Games
            _w("Ice Skate", "冰鞋", "Glide smoothly on the ice!", "26F8"),
            _w("Ski", "滑雪", "Whoosh down snowy hills!", "1F3BF"),
            _w("Kite", "风筝", "Fly your kite in the breeze!", "1FA81"),
            _w("Yo-Yo", "悠悠球", "Down and up spins the yo-yo!", "1FA80"),
            _w("Puzzle", "拼图", "Snap the puzzle pieces in!", "1F9E9"),
            _w("Chess", "国际象棋", "Move a clever chess piece!", "265F"),
            _w("Dice", "骰子", "Roll the dice and count!", "1F3B2"),
            _w("Target", "靶心", "Aim right for the bullseye!", "1F3AF"),
            _w("Sled", "雪橇", "Zoom down a snowy slope!", "1F6F7"),
            _w("Boomerang", "回旋镖", "Toss and watch it come back!", "1FA83"),
            # Unit 3: Musical Instruments
            _w("Drum", "小鼓", "Boom boom, beat the drum!", "1F941"),
            _w("Piano", "钢琴", "Play black and white keys!", "1F3B9"),
            _w("Guitar", "吉他", "Strum a sunny guitar tune!", "1F3B8"),
            _w("Violin", "小提琴", "Sweet bow on violin strings!", "1F3BB"),
            _w("Trumpet", "小号", "Toot toot, shiny trumpet!", "1F3BA"),
            _w("Saxophone", "萨克斯", "Smooth jazzy saxophone!", "1F3B7"),
            _w("Accordion", "手风琴", "Squeeze to play cheerful music!", "1FA97"),
            _w("Microphone", "麦克风", "Sing loudly on stage!", "1F3A4"),
            _w("Headphones", "耳机", "Listen to music cozy!", "1F3A7"),
            _w("Music Note", "音符", "Happy melodies in the air!", "1F3B5"),
        ),
    ),

    # ------------------------------------------------------------------ 15. Jobs & Places (30)
    CategorySpec(
        order=15,
        pack_id="15_people_places",
        slug="people_places",
        title_en="Jobs & Places",
        title_zh="职业场所",
        cover_art="1F3EB",
        intro_en="Jobs and places! Meet helpers and visit cool places!",
        words=(
            # Unit 1: Community Helpers
            _w("Doctor", "医生", "Kind doctor helps us heal!", "1FA7A"),
            _w("Teacher", "老师", "Teacher helps us learn new things!", "1F9D1-200D-1F3EB"),
            _w("Police", "警察", "Keeps our neighborhood safe!", "1F46E"),
            _w("Firefighter", "消防员", "Brave helper puts out fires!", "1F9D1-200D-1F692"),
            _w("Chef", "厨师", "Cooks delicious healthy food!", "1F9D1-200D-1F373"),
            _w("Farmer", "农民", "Grows fresh fruits and corn!", "1F9D1-200D-1F33E"),
            _w("Artist", "画家", "Paints colorful masterpieces!", "1F9D1-200D-1F3A8"),
            _w("Singer", "歌手", "Sings sweet songs on stage!", "1F9D1-200D-1F3A4"),
            _w("Pilot", "飞行员", "Flies airplanes through clouds!", "1F9D1-200D-2708-FE0F"),
            _w("Astronaut", "宇航员", "Explores stars in outer space!", "1F9D1-200D-1F680"),
            # Unit 2: More Roles & Fantasy
            _w("Scientist", "科学家", "Discovers how things work!", "1F9D1-200D-1F52C"),
            _w("Builder", "建筑师", "Builds strong safe houses!", "1F477"),
            _w("Judge", "法官", "Fair and wise in court!", "1F9D1-200D-2696-FE0F"),
            _w("Detective", "侦探", "Finds clues with a magnifier!", "1F575"),
            _w("Princess", "公主", "Kind princess in a story!", "1F478"),
            _w("Prince", "王子", "Brave prince on a quest!", "1F934"),
            _w("Fairy", "小仙女", "Sparkling magic fairy wings!", "1F9DA"),
            _w("Robot", "机器人", "Beep boop, clever helper!", "1F916"),
            _w("Superhero", "超级英雄", "Flies in to lend a hand!", "1F9B8"),
            _w("Wizard", "魔法师", "Waves a starry magic wand!", "1F9D9"),
            # Unit 3: Places Around Town
            _w("School", "学校", "Learn and play with friends!", "1F3EB"),
            _w("Hospital", "医院", "Where doctors care for us!", "1F3E5"),
            _w("Castle", "城堡", "Tall storybook stone castle!", "1F3F0"),
            _w("Factory", "工厂", "Makes toys and useful goods!", "1F3ED"),
            _w("Bank", "银行", "Keeps savings safe inside!", "img:upgrades/bank.png"),
            _w("Hotel", "酒店", "Cozy room when traveling!", "1F3E8"),
            _w("Shop", "商店", "Buy fresh snacks and toys!", "1F3EA"),
            _w("Park", "公园", "Green trees and sunny paths!", "img:upgrades/park.png"),
            _w("Circus", "马戏团", "Big striped tent of fun!", "img:upgrades/circus.png"),
            _w("Bridge", "大桥", "Crosses safely over rivers!", "img:upgrades/bridge.png"),
        ),
    ),
)


def validate_catalogue(openmoji_zip: Path | None = None) -> tuple[int, int, list[str]]:
    """Verify exact 15 categories / 54 units / 540 unique words, PNG art, and OpenMoji SVG presence."""
    errors: list[str] = []
    if len(CATEGORIES) != 15:
        errors.append(f"Expected 15 categories, got {len(CATEGORIES)}")

    seen_words: set[str] = set()
    seen_slugs: set[str] = set()
    total_words = 0
    total_units = 0

    svg_names: set[str] | None = None
    if openmoji_zip is not None and openmoji_zip.is_file():
        with zipfile.ZipFile(openmoji_zip) as zf:
            svg_names = set(zf.namelist())

    def check_art(spec: str, ctx: str) -> None:
        if spec.startswith(("num:", "shape:")):
            return
        if spec.startswith("img:"):
            rel = spec[4:]
            if not rel or not (ROOT / "assets" / "english_art" / rel).is_file():
                errors.append(f"{ctx}: missing illustration assets/english_art/{rel}")
            return
        if spec.startswith("color:"):
            parts = spec.split(":")
            if len(parts) != 3:
                errors.append(f"{ctx}: malformed color spec {spec!r}")
                return
            hex_code = parts[2]
        else:
            hex_code = spec
        if svg_names is not None and f"{hex_code}.svg" not in svg_names:
            errors.append(f"{ctx}: missing OpenMoji SVG {hex_code}.svg")

    for cat in CATEGORIES:
        if "\u00b7" in cat.title_zh or "\u00b7" in cat.title_en:
            errors.append(f"{cat.slug}: forbidden U+00B7 in category title")
        if cat.slug in seen_slugs:
            errors.append(f"Duplicate slug: {cat.slug}")
        seen_slugs.add(cat.slug)
        if len(cat.words) % 10 != 0:
            errors.append(f"{cat.slug}: word count {len(cat.words)} is not a multiple of 10")
        check_art(cat.cover_art, f"cat:{cat.slug}")
        total_words += len(cat.words)
        total_units += len(cat.words) // 10
        for w in cat.words:
            key = w.word_en.lower()
            if key in seen_words:
                errors.append(f"Duplicate word_en: {w.word_en!r}")
            seen_words.add(key)
            if len(w.word_en.encode("ascii")) >= 24:
                errors.append(f"word_en too long: {w.word_en!r}")
            if len(w.sub_en.encode("ascii")) >= 40:
                errors.append(f"sub_en too long: {w.sub_en!r}")
            if "\u00b7" in w.word_zh or "\u00b7" in w.sub_en:
                errors.append(f"{w.word_en}: forbidden U+00B7")
            check_art(w.art, f"word:{cat.slug}/{w.word_en}")

    if total_words != 540:
        errors.append(f"Expected 540 total words, got {total_words}")
    if total_units != 54:
        errors.append(f"Expected 54 total units, got {total_units}")
    return total_words, total_units, errors


if __name__ == "__main__":
    zip_path = ROOT / "build" / "cache" / "openmoji-svg-black.zip"
    tw, tu, errs = validate_catalogue(zip_path if zip_path.is_file() else None)
    print(f"Catalogue check: {len(CATEGORIES)} categories, {tu} units, {tw} words, {len(errs)} errors")
    for e in errs:
        print("  ERROR:", e)
    raise SystemExit(1 if errs else 0)
