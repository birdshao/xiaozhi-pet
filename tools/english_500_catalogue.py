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
        cover_art="img:game/apple.png",
        intro_en="Fruits and veggies! Fresh and yummy!",
        words=(
            # Unit 1: Everyday Fruits
            _w("Apple", "苹果", "A sweet crunchy apple!", "img:game/apple.png"),
            _w("Banana", "香蕉", "Peel a yummy banana!", "img:game/banana.png"),
            _w("Orange", "橙子", "Juicy sweet orange!", "img:v20/orange.png"),
            _w("Grapes", "葡萄", "A bunch of juicy grapes!", "img:game/grapes.png"),
            _w("Strawberry", "草莓", "Sweet red strawberry!", "img:v20/strawberry.png"),
            _w("Watermelon", "西瓜", "Cool summer watermelon!", "img:v20/watermelon.png"),
            _w("Peach", "桃子", "Soft and sweet peach!", "img:v20/peach.png"),
            _w("Pear", "梨子", "Crisp and juicy pear!", "img:v20/pear.png"),
            _w("Cherry", "樱桃", "Two cute little cherries!", "img:v20/cherry.png"),
            _w("Lemon", "柠檬", "Tangy yellow lemon!", "img:v20/lemon.png"),
            # Unit 2: Tropical & Berries
            _w("Pineapple", "菠萝", "Sweet spiky pineapple!", "img:v20/pineapple.png"),
            _w("Mango", "芒果", "Golden sweet mango!", "img:v20/mango.png"),
            _w("Kiwi", "猕猴桃", "Fuzzy green kiwi fruit!", "img:v20/kiwi.png"),
            _w("Coconut", "椰子", "Hard shell, sweet coconut!", "img:v20/coconut.png"),
            _w("Melon", "哈密瓜", "Round and sweet melon!", "img:v20/melon.png"),
            _w("Blueberry", "蓝莓", "Tiny sweet blueberries!", "img:v20/blueberry.png"),
            _w("Avocado", "牛油果", "Creamy green avocado!", "img:v20/avocado.png"),
            _w("Olive", "橄榄", "Little green olive!", "img:v20/olive.png"),
            _w("Chestnut", "栗子", "Warm roasted chestnut!", "img:v20/chestnut.png"),
            _w("Peanut", "花生", "Crunchy little peanut!", "img:v20/peanut.png"),
            # Unit 3: Vegetables
            _w("Tomato", "西红柿", "Plump juicy tomato!", "img:v20/tomato.png"),
            _w("Carrot", "胡萝卜", "Crunchy bunny carrot!", "img:game/carrot.png"),
            _w("Corn", "玉米", "Sweet golden corn!", "img:v20/corn.png"),
            _w("Potato", "土豆", "Yummy round potato!", "img:v20/potato.png"),
            _w("Broccoli", "西兰花", "Tiny green broccoli tree!", "img:v20/broccoli.png"),
            _w("Cucumber", "黄瓜", "Cool crisp cucumber!", "img:v20/cucumber.png"),
            _w("Mushroom", "蘑菇", "Little umbrella mushroom!", "img:v20/mushroom.png"),
            _w("Onion", "洋葱", "Layered round onion!", "img:v20/onion.png"),
            _w("Garlic", "大蒜", "Cloves of white garlic!", "img:v20/garlic.png"),
            _w("Pumpkin", "南瓜", "Big round autumn pumpkin!", "img:v20/pumpkin.png"),
        ),
    ),

    # ------------------------------------------------------------------ 3. Food & Drinks (40)
    CategorySpec(
        order=3,
        pack_id="03_food_drinks",
        slug="food_drinks",
        title_en="Food & Drinks",
        title_zh="美味餐桌",
        cover_art="img:game/cake.png",
        intro_en="Food and drinks! Time for a yummy meal!",
        words=(
            # Unit 1: Breakfast & Drinks
            _w("Milk", "牛奶", "Drink your healthy milk!", "img:v20/milk.png"),
            _w("Water", "清水", "Fresh cool drinking water!", "img:v20/water.png"),
            _w("Juice", "果汁", "Sweet fruit juice box!", "img:v20/juice.png"),
            _w("Tea", "热茶", "A warm cup of tea!", "img:v20/tea.png"),
            _w("Bread", "面包", "Warm and soft bread!", "img:game/bread.png"),
            _w("Egg", "鸡蛋", "A smooth healthy egg!", "img:v20/egg.png"),
            _w("Cheese", "奶酪", "Yummy cheese with holes!", "img:v20/cheese.png"),
            _w("Butter", "黄油", "Creamy yellow butter!", "img:v20/butter.png"),
            _w("Honey", "蜂蜜", "Sweet golden honey pot!", "img:v20/honey.png"),
            _w("Pancake", "松饼", "Tall stack of pancakes!", "img:v20/pancake.png"),
            # Unit 2: Main Meals
            _w("Rice", "米饭", "A warm bowl of rice!", "img:v20/rice.png"),
            _w("Noodles", "面条", "Slurp yummy noodles!", "img:v20/noodles.png"),
            _w("Pizza", "披萨", "Cheesy triangle pizza!", "img:v20/pizza.png"),
            _w("Burger", "汉堡", "A big stacked burger!", "img:v20/burger.png"),
            _w("Sandwich", "三明治", "Fresh triangle sandwich!", "img:v20/sandwich.png"),
            _w("Soup", "热汤", "Warm soup in a pot!", "img:v20/soup.png"),
            _w("Salad", "沙拉", "Crisp green veggie salad!", "img:v20/salad.png"),
            _w("Meat", "肉排", "Tasty cooked meat!", "img:v20/meat.png"),
            _w("Dumpling", "饺子", "Plump folded dumpling!", "img:v20/dumpling.png"),
            _w("Sushi", "寿司", "Neat little sushi roll!", "img:v20/sushi.png"),
            # Unit 3: Treats & Snacks
            _w("Cake", "蛋糕", "Happy birthday cake!", "img:game/cake.png"),
            _w("Cookie", "饼干", "Crunchy chocolate cookie!", "img:v20/cookie.png"),
            _w("Ice Cream", "冰淇淋", "Cool sweet ice cream!", "img:v20/ice_cream.png"),
            _w("Candy", "糖果", "Wrapped sweet candy!", "img:v20/candy.png"),
            _w("Lollipop", "棒棒糖", "Swirly sweet lollipop!", "img:v20/lollipop.png"),
            _w("Chocolate", "巧克力", "Rich chocolate bar!", "img:v20/chocolate.png"),
            _w("Donut", "甜甜圈", "Round frosted donut!", "img:v20/donut.png"),
            _w("Pie", "果派", "Warm baked fruit pie!", "img:v20/pie.png"),
            _w("Popcorn", "爆米花", "Pop pop, movie popcorn!", "img:v20/popcorn.png"),
            _w("Waffle", "华夫饼", "Crisp golden waffle!", "img:v20/waffle.png"),
            # Unit 4: More Foods & Tableware
            _w("Fries", "薯条", "Crispy french fries!", "img:v20/fries.png"),
            _w("Hot Dog", "热狗", "Warm bun and sausage!", "img:v20/hot_dog.png"),
            _w("Taco", "玉米卷", "Crunchy stuffed taco!", "img:v20/taco.png"),
            _w("Croissant", "牛角包", "Flaky crescent croissant!", "img:v20/croissant.png"),
            _w("Pretzel", "椒盐卷饼", "Twisty baked pretzel!", "img:v20/pretzel.png"),
            _w("Salt", "食盐", "A tiny pinch of salt!", "img:v20/salt.png"),
            _w("Spoon", "勺子", "Scoop soup with a spoon!", "img:v20/spoon.png"),
            _w("Fork", "叉子", "Pick up food with a fork!", "img:v20/fork.png"),
            _w("Bowl", "碗", "A deep meal bowl!", "img:v20/bowl.png"),
            _w("Chopsticks", "筷子", "Two neat chopsticks!", "img:v20/chopsticks.png"),
        ),
    ),

    # ------------------------------------------------------------------ 4. Vehicles (30)
    CategorySpec(
        order=4,
        pack_id="04_vehicles",
        slug="vehicles",
        title_en="Vehicles",
        title_zh="交通出行",
        cover_art="img:game/car.png",
        intro_en="Vehicles! Beep beep, let's go on a trip!",
        words=(
            # Unit 1: Road Favorites
            _w("Car", "小汽车", "Beep beep goes the car!", "img:game/car.png"),
            _w("Bus", "公交车", "The big bus goes to town!", "img:game/bus.png"),
            _w("Taxi", "出租车", "Yellow city taxi cab!", "img:v20/taxi.png"),
            _w("Truck", "大卡车", "Strong delivery truck!", "img:v20/truck.png"),
            _w("Bike", "自行车", "Pedal your happy bike!", "img:game/bike.png"),
            _w("Scooter", "滑板车", "Zip along on a scooter!", "img:v20/scooter.png"),
            _w("Motorcycle", "摩托车", "Zoom zoom motorcycle!", "img:v20/motorcycle.png"),
            _w("Fire Truck", "消防车", "Woo woo, here to help!", "img:game/fire_truck.png"),
            _w("Ambulance", "救护车", "Fast rescue ambulance!", "img:game/ambulance.png"),
            _w("Police Car", "警车", "Flashing blue police car!", "img:v20/police_car.png"),
            # Unit 2: Rail, Air & Space
            _w("Train", "火车", "Choo choo goes the train!", "img:game/train.png"),
            _w("Metro", "地铁", "Fast underground metro!", "img:v20/metro.png"),
            _w("Tram", "电车", "Ding ding goes the tram!", "img:v20/tram.png"),
            _w("Tractor", "拖拉机", "Big wheels on the farm!", "img:v20/tractor.png"),
            _w("Plane", "飞机", "Flying high in the sky!", "img:game/plane.png"),
            _w("Helicopter", "直升机", "Spinning rotor blades!", "img:v20/helicopter.png"),
            _w("Rocket", "火箭", "Blast off into space!", "img:v20/rocket.png"),
            _w("Hot Balloon", "热气球", "Floating gently in air!", "img:v20/hot_balloon.png"),
            _w("Parachute", "降落伞", "Floating safely down!", "img:v20/parachute.png"),
            _w("Cable Car", "缆车", "Gliding over mountains!", "img:v20/cable_car.png"),
            # Unit 3: Water & Traffic
            _w("Boat", "小船", "Rowing on calm water!", "img:game/boat.png"),
            _w("Ship", "大轮船", "Giant ship on the ocean!", "img:v20/ship.png"),
            _w("Canoe", "独木舟", "Paddle a sleek canoe!", "img:v20/canoe.png"),
            _w("Speedboat", "快艇", "Zipping over the waves!", "img:v20/speedboat.png"),
            _w("Anchor", "船锚", "Heavy anchor holds ships!", "img:v20/anchor.png"),
            _w("Skateboard", "滑板", "Roll smoothly on wheels!", "img:v20/skateboard.png"),
            _w("Wheel", "车轮", "Round and round it spins!", "img:v20/wheel.png"),
            _w("Traffic Light", "红绿灯", "Red stop, green go!", "img:v20/traffic_light.png"),
            _w("Stop Sign", "停止牌", "Stop and look both ways!", "img:v20/stop_sign.png"),
            _w("Map", "地图", "Find the way on a map!", "img:v20/map.png"),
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
            _w("Eye", "眼睛", "Blink blink, see the world!", "img:v20/eye.png"),
            _w("Ear", "耳朵", "Listen carefully with ears!", "img:v20/ear.png"),
            _w("Nose", "鼻子", "Sniff sniff, smell flowers!", "img:v20/nose.png"),
            _w("Mouth", "嘴巴", "Smile and speak kindly!", "img:v20/mouth.png"),
            _w("Tooth", "牙齿", "Brush your shiny teeth!", "img:v20/tooth.png"),
            _w("Tongue", "舌头", "Taste sweet yummy food!", "img:v20/tongue.png"),
            _w("Brain", "大脑", "Think bright clever ideas!", "img:v20/brain.png"),
            _w("Heart", "心脏", "Thump thump, loving heart!", "img:v20/heart.png"),
            _w("Bone", "骨头", "Strong bones hold us up!", "img:v20/bone.png"),
            _w("Muscle", "肌肉", "Flex your strong muscles!", "img:v20/muscle.png"),
            # Unit 2: Hands & Limbs
            _w("Hand", "小手", "Wave hello with your hand!", "img:v20/hand.png"),
            _w("Finger", "手指", "Count with your fingers!", "img:v20/finger.png"),
            _w("Thumb", "大拇指", "Thumbs up, great job!", "img:v20/thumb.png"),
            _w("Fist", "拳头", "Bump fists like friends!", "img:v20/fist.png"),
            _w("Foot", "小脚", "Stomp stomp, little foot!", "img:v20/foot.png"),
            _w("Leg", "腿", "Run and jump with legs!", "img:v20/leg.png"),
            _w("Footprint", "脚印", "Steps left in the sand!", "img:v20/footprint.png"),
            _w("Lungs", "肺", "Take a deep calm breath!", "img:v20/lungs.png"),
            _w("Hair", "头发", "Comb your neat soft hair!", "img:v20/hair.png"),
            _w("Beard", "胡子", "Grandpa's cozy beard!", "img:v20/beard.png"),
            # Unit 3: Family & Friends
            _w("Baby", "宝宝", "A sweet giggling baby!", "img:v20/baby.png"),
            _w("Boy", "男孩", "A cheerful little boy!", "img:v20/boy.png"),
            _w("Girl", "女孩", "A bright happy girl!", "img:v20/girl.png"),
            _w("Man", "爸爸", "Kind and tall grown-up!", "img:v20/man.png"),
            _w("Woman", "妈妈", "Warm and loving mom!", "img:v20/woman.png"),
            _w("Grandpa", "爷爷", "Gentle smiling grandpa!", "img:v20/grandpa.png"),
            _w("Grandma", "奶奶", "Sweet caring grandma!", "img:v20/grandma.png"),
            _w("Family", "一家人", "Together with our family!", "img:v20/family.png"),
            _w("Friend", "好朋友", "Playing with best friends!", "img:v20/friend.png"),
            _w("Child", "小朋友", "A curious happy child!", "img:v20/child.png"),
        ),
    ),

    # ------------------------------------------------------------------ 6. Clothes (30)
    CategorySpec(
        order=6,
        pack_id="06_clothes",
        slug="clothes",
        title_en="Clothes",
        title_zh="衣帽穿搭",
        cover_art="img:game/tshirt.png",
        intro_en="Clothes! Let's get dressed for the day!",
        words=(
            # Unit 1: Everyday Wear
            _w("Hat", "帽子", "Wear a hat in the sun!", "img:game/hat.png"),
            _w("Cap", "鸭舌帽", "A cool sporty cap!", "img:v20/cap.png"),
            _w("T-Shirt", "短袖衫", "Comfy everyday T-shirt!", "img:game/tshirt.png"),
            _w("Shirt", "衬衫", "A neat buttoned shirt!", "img:v20/shirt.png"),
            _w("Coat", "外套", "Cozy coat for cold wind!", "img:v20/coat.png"),
            _w("Dress", "连衣裙", "A pretty twirling dress!", "img:v20/dress.png"),
            _w("Pants", "长裤", "Comfy blue jeans pants!", "img:v20/pants.png"),
            _w("Shorts", "短裤", "Cool shorts for summer!", "img:v20/shorts.png"),
            _w("Socks", "袜子", "Warm socks for your feet!", "img:v20/socks.png"),
            _w("Shoe", "鞋子", "Put on your tidy shoes!", "img:game/shoe.png"),
            # Unit 2: Weather & Footwear
            _w("Boot", "靴子", "Splash in rainy boots!", "img:v20/boot.png"),
            _w("Sandal", "凉鞋", "Breezy beach sandals!", "img:v20/sandal.png"),
            _w("Scarf", "围巾", "Soft scarf keeps you warm!", "img:game/scarf.png"),
            _w("Gloves", "手套", "Warm gloves for snow!", "img:game/gloves.png"),
            _w("Glasses", "眼镜", "Clear glasses help us see!", "img:v20/glasses.png"),
            _w("Sunglasses", "太阳镜", "Cool shades in bright sun!", "img:game/sunglasses.png"),
            _w("Umbrella", "雨伞", "Open up on rainy days!", "img:game/umbrella.png"),
            _w("Crown", "皇冠", "A shiny royal crown!", "img:v20/crown.png"),
            _w("Ribbon", "蝴蝶结", "A pretty tied ribbon!", "img:v20/ribbon.png"),
            _w("Kimono", "和服", "A festive traditional robe!", "img:v20/kimono.png"),
            # Unit 3: Bags & Accessories
            _w("Backpack", "双肩包", "Pack your school backpack!", "img:v20/backpack.png"),
            _w("Bag", "手提包", "Carry treats in a bag!", "img:v20/bag.png"),
            _w("Purse", "零钱包", "A tiny coin purse!", "img:v20/purse.png"),
            _w("Suitcase", "行李箱", "Ready for a fun trip!", "img:v20/suitcase.png"),
            _w("Ring", "戒指", "A sparkling little ring!", "img:v20/ring.png"),
            _w("Necklace", "项链", "Beads on a pretty string!", "img:v20/necklace.png"),
            _w("Watch", "手表", "Check the time on a watch!", "img:v20/watch.png"),
            _w("Button", "纽扣", "Round button on a coat!", "img:v20/button.png"),
            _w("Safety Pin", "别针", "Clip fabric safely shut!", "img:v20/safety_pin.png"),
            _w("Comb", "梳子", "Brush hair smooth and neat!", "img:v20/comb.png"),
        ),
    ),

    # ------------------------------------------------------------------ 7. Home & Daily (40)
    CategorySpec(
        order=7,
        pack_id="07_home_daily",
        slug="home_daily",
        title_en="Home & Daily",
        title_zh="温馨家居",
        cover_art="img:v20/house.png",
        intro_en="Home and daily things! Look around our cozy house!",
        words=(
            # Unit 1: Rooms & Furniture
            _w("House", "房子", "Our sweet cozy home!", "img:v20/house.png"),
            _w("Door", "门", "Knock knock, open the door!", "img:v20/door.png"),
            _w("Window", "窗户", "Look out the bright window!", "img:v20/window.png"),
            _w("Bed", "小床", "Rest in your cozy bed!", "img:v20/bed.png"),
            _w("Chair", "椅子", "Sit nicely on a chair!", "img:v20/chair.png"),
            _w("Sofa", "沙发", "Soft sofa for story time!", "img:v20/sofa.png"),
            _w("Lamp", "台灯", "Turn on the warm lamp!", "img:v20/lamp.png"),
            _w("Clock", "时钟", "Tick tock goes the clock!", "img:v20/clock.png"),
            _w("Mirror", "镜子", "Smile at yourself inside!", "img:v20/mirror.png"),
            _w("Ladder", "梯子", "Climb safely step by step!", "img:v20/ladder.png"),
            # Unit 2: Bath & Clean
            _w("Bathtub", "浴缸", "Splash in a bubble bath!", "img:v20/bathtub.png"),
            _w("Shower", "淋浴", "Warm rain from the shower!", "img:v20/shower.png"),
            _w("Toilet", "马桶", "Flush and wash your hands!", "img:v20/toilet.png"),
            _w("Soap", "香皂", "Bubbly clean hand soap!", "img:v20/soap.png"),
            _w("Toothbrush", "牙刷", "Brush morning and night!", "img:v20/toothbrush.png"),
            _w("Sponge", "海绵", "Squishy cleaning sponge!", "img:v20/sponge.png"),
            _w("Broom", "扫帚", "Sweep the floor tidy!", "img:v20/broom.png"),
            _w("Basket", "篮子", "Carry toys in a basket!", "img:v20/basket.png"),
            _w("Bucket", "水桶", "Fill the bucket with water!", "img:v20/bucket.png"),
            _w("Trash Can", "垃圾桶", "Put wrappers inside neatly!", "img:v20/trash_can.png"),
            # Unit 3: Kitchen & Tools
            _w("Cup", "杯子", "Sip warm water from a cup!", "img:game/cup.png"),
            _w("Teapot", "茶壶", "Pour tea from the spout!", "img:v20/teapot.png"),
            _w("Bottle", "奶瓶", "A baby milk bottle!", "img:v20/bottle.png"),
            _w("Knife", "厨刀", "Careful, sharp kitchen knife!", "img:v20/knife.png"),
            _w("Pan", "平底锅", "Sizzle eggs in a pan!", "img:v20/pan.png"),
            _w("Key", "钥匙", "Turn the key to unlock!", "img:v20/key.png"),
            _w("Lock", "锁头", "Click, safely locked shut!", "img:v20/lock.png"),
            _w("Box", "纸箱", "A big cardboard box!", "img:v20/box.png"),
            _w("Hammer", "锤子", "Tap tap goes the hammer!", "img:v20/hammer.png"),
            _w("Wrench", "扳手", "Fix bolts with a wrench!", "img:v20/wrench.png"),
            # Unit 4: Electronics & Cozy Toys
            _w("Phone", "手机", "Ring ring, say hello!", "img:game/phone.png"),
            _w("Television", "电视", "Watch cartoons together!", "img:v20/television.png"),
            _w("Computer", "电脑", "Type and learn on screen!", "img:v20/computer.png"),
            _w("Camera", "照相机", "Click, take a happy photo!", "img:v20/camera.png"),
            _w("Flashlight", "手电筒", "Shine light in the dark!", "img:v20/flashlight.png"),
            _w("Battery", "电池", "Full power to run toys!", "img:v20/battery.png"),
            _w("Candle", "蜡烛", "Make a birthday wish!", "img:v20/candle.png"),
            _w("Teddy Bear", "泰迪熊", "Soft bedtime teddy bear!", "img:v20/teddy_bear.png"),
            _w("Gift", "礼物", "A wrapped surprise gift!", "img:v20/gift.png"),
            _w("Balloon", "气球", "Floating party balloon!", "img:v20/balloon.png"),
        ),
    ),

    # ------------------------------------------------------------------ 8. Nature & Space (40)
    CategorySpec(
        order=8,
        pack_id="08_nature_space",
        slug="nature_space",
        title_en="Nature & Space",
        title_zh="自然天地",
        cover_art="img:v20/sun.png",
        intro_en="Nature and space! Look at the sun, trees, and stars!",
        words=(
            # Unit 1: Sky & Weather
            _w("Sun", "太阳", "Good morning, bright sun!", "img:v20/sun.png"),
            _w("Moon", "月亮", "Good night, sleepy moon!", "img:v20/moon.png"),
            _w("Star", "星星", "Twinkle twinkle little star!", "img:v20/star.png"),
            _w("Cloud", "云朵", "Fluffy cloud in the sky!", "img:v20/cloud.png"),
            _w("Rain", "下雨", "Pitter patter falls rain!", "img:v20/rain.png"),
            _w("Snow", "雪花", "Soft winter snowflakes!", "img:v20/snow.png"),
            _w("Rainbow", "彩虹", "Colorful arch after rain!", "img:v20/rainbow.png"),
            _w("Wind", "微风", "Whoosh blows the cool wind!", "img:v20/wind.png"),
            _w("Lightning", "闪电", "Bright flash in a storm!", "img:v20/lightning.png"),
            _w("Tornado", "龙卷风", "A spinning swirl of wind!", "img:v20/tornado.png"),
            # Unit 2: Plants & Flowers
            _w("Tree", "大树", "Tall shady leafy tree!", "img:v20/tree.png"),
            _w("Pine Tree", "松树", "Green pine all year round!", "img:v20/pine_tree.png"),
            _w("Palm Tree", "椰子树", "Sunny beach palm tree!", "img:v20/palm_tree.png"),
            _w("Leaf", "树叶", "Fresh green leaf on twigs!", "img:v20/leaf.png"),
            _w("Flower", "花朵", "A sweet blooming flower!", "img:game/flower.png"),
            _w("Rose", "玫瑰", "A fragrant garden rose!", "img:v20/rose.png"),
            _w("Tulip", "郁金香", "Bright spring tulip!", "img:v20/tulip.png"),
            _w("Sunflower", "向日葵", "Faces the warm bright sun!", "img:v20/sunflower.png"),
            _w("Cactus", "仙人掌", "Prickly desert cactus!", "img:v20/cactus.png"),
            _w("Sprout", "嫩芽", "A tiny plant growing up!", "img:v20/sprout.png"),
            # Unit 3: Land & Sea
            _w("Mountain", "高山", "Tall snowy mountain peak!", "img:v20/mountain.png"),
            _w("Volcano", "火山", "A fiery smoking volcano!", "img:v20/volcano.png"),
            _w("Island", "海岛", "Little island in the sea!", "img:v20/island.png"),
            _w("Beach", "海滩", "Warm sand by the ocean!", "img:v20/beach.png"),
            _w("Desert", "沙漠", "Dry sunny sandy desert!", "img:v20/desert.png"),
            _w("Ocean Wave", "海浪", "Splashy curling sea wave!", "img:v20/ocean_wave.png"),
            _w("Fire", "火焰", "Warm glowing campfire!", "img:v20/fire.png"),
            _w("Rock", "石头", "A smooth sturdy rock!", "img:v20/rock.png"),
            _w("Wood", "木头", "Logs cut from fallen trees!", "img:v20/wood.png"),
            _w("Shell", "贝壳", "Pretty spiral sea shell!", "img:v20/shell.png"),
            # Unit 4: Wild & Space
            _w("Feather", "羽毛", "Light soft bird feather!", "img:v20/feather.png"),
            _w("Nest", "鸟窝", "Cozy home for baby birds!", "img:v20/nest.png"),
            _w("Snowman", "雪人", "A smiling winter snowman!", "img:v20/snowman.png"),
            _w("Earth", "地球", "Our blue and green planet!", "img:v20/earth.png"),
            _w("Planet", "行星", "Saturn has bright rings!", "img:v20/planet.png"),
            _w("Comet", "彗星", "Zooming star with a tail!", "img:v20/comet.png"),
            _w("Sunrise", "日出", "Sun wakes up each morning!", "img:v20/sunrise.png"),
            _w("Night", "夜晚", "Starry dark bedtime sky!", "img:v20/night.png"),
            _w("Tent", "帐篷", "Cozy camping tent!", "img:v20/tent.png"),
            _w("Compass", "指南针", "Points north to guide us!", "img:v20/compass.png"),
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
            _adj("Red", "红色", "Red like a sweet apple!", "color:RED:img:game/apple.png"),
            _adj("Yellow", "黄色", "Yellow like the sunny sun!", "color:YLW:img:v20/sun.png"),
            _adj("Blue", "蓝色", "Blue like the ocean whale!", "color:BLU:img:animals/whale.png"),
            _adj("Green", "绿色", "Green like a fresh leaf!", "color:GRN:img:v20/leaf.png"),
            _adj("Orange Color", "橙色", "Orange like a juicy carrot!", "color:ORG:img:game/carrot.png"),
            _adj("Purple", "紫色", "Purple like sweet grapes!", "color:PRP:img:game/grapes.png"),
            _adj("Pink", "粉色", "Pink like a cute piglet!", "color:PNK:img:animals/pig.png"),
            _adj("Brown", "棕色", "Brown like a cuddly bear!", "color:BRN:img:animals/bear.png"),
            _adj("Black", "黑色", "Black like a night cat!", "color:BLK:img:animals/cat.png"),
            _adj("White", "白色", "White like fluffy snow!", "color:WHT:img:v20/snowman.png"),
            # Unit 2: More Colors & Basic Shapes
            _adj("Gray", "灰色", "Gray like a big elephant!", "color:GRY:img:animals/elephant.png"),
            _adj("Gold", "金色", "Gold like a bright crown!", "color:GLD:img:v20/crown.png"),
            _adj("Silver", "银色", "Silver like a shiny spoon!", "color:SLV:img:v20/spoon.png"),
            _w("Circle", "圆形", "Round and round like a wheel!", "shape:circle"),
            _w("Square", "正方形", "Four neat equal sides!", "shape:square"),
            _w("Triangle", "三角形", "Three sharp pointy corners!", "shape:triangle"),
            _w("Rectangle", "长方形", "Long like a story book!", "shape:rectangle"),
            _w("Oval", "椭圆形", "Smooth like a little egg!", "shape:oval"),
            _w("Diamond", "菱形", "Shaped like a flying kite!", "shape:diamond"),
            _w("Star Shape", "五角星", "Five bright pointy tips!", "shape:star"),
            # Unit 3: Fun Shapes & Symbols
            _w("Heart Shape", "心形", "A loving curved heart!", "shape:heart"),
            _w("Cube", "立方体", "A solid 3D toy block!", "img:v20/cube.png"),
            _w("Spiral", "螺旋形", "Twirling round and round!", "img:v20/spiral.png"),
            _w("Cross", "十字形", "Two lines crossing neatly!", "shape:cross"),
            _w("Arrow", "箭头", "Points the way to go!", "img:v20/arrow.png"),
            _w("Ring Shape", "圆环", "A circle with a hole!", "shape:ring"),
            _w("Crescent", "月牙形", "Curved like a slim moon!", "shape:crescent"),
            _w("Hexagon", "六边形", "Six sides like honeycomb!", "shape:hexagon"),
            _w("Flag", "小旗子", "Waving proudly in wind!", "img:v20/flag.png"),
            _w("Checkmark", "对勾", "All done, great work!", "img:v20/checkmark.png"),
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
            _num("Hundred", "一百", "One big hundred, hooray!", "img:v20/hundred.png"),
            _num("First", "第一名", "Gold medal for first!", "img:v20/first.png"),
            _num("Second", "第二名", "Silver medal for second!", "img:v20/second.png"),
            _num("Third", "第三名", "Bronze medal for third!", "img:v20/third.png"),
            _w("Plus", "加号", "Put numbers together!", "img:v20/plus.png"),
            _w("Minus", "减号", "Take a few away!", "img:v20/minus.png"),
            # Unit 3: Time & Calendar
            _w("Calendar", "日历", "Mark each special day!", "img:v20/calendar.png"),
            _w("Hourglass", "沙漏", "Sand trickles down slowly!", "img:v20/hourglass.png"),
            _w("Alarm", "闹钟", "Ring ring, wake up now!", "img:game/alarm_clock.png"),
            _w("Stopwatch", "秒表", "Ready, set, race fast!", "img:v20/stopwatch.png"),
            _w("Morning", "早晨", "Bright sun starts the day!", "img:v20/morning.png"),
            _w("Noon", "中午", "Sun high at lunch time!", "img:v20/noon.png"),
            _w("Evening", "傍晚", "Orange sky before night!", "img:v20/evening.png"),
            _w("Birthday", "生日", "Blow out birthday candles!", "img:v20/birthday.png"),
            _w("Half", "一半", "Split evenly in two!", "shape:half"),
            _w("Pair", "一对", "Two things that match!", "img:v20/pair.png"),
        ),
    ),

    # ------------------------------------------------------------------ 11. Actions & Verbs (40)
    CategorySpec(
        order=11,
        pack_id="11_actions",
        slug="actions",
        title_en="Actions",
        title_zh="开心动作",
        cover_art="img:v20/run.png",
        intro_en="Actions! Move your body and act along!",
        words=(
            # Unit 1: Moving
            _v("Walk", "走路", "Walk step by step!", "img:v20/walk.png"),
            _v("Run", "跑步", "Run fast on the track!", "img:v20/run.png"),
            _v("Jump", "跳跃", "Jump up high in the air!", "img:v20/jump.png"),
            _v("Dance", "跳舞", "Dance to happy music!", "img:v20/dance.png"),
            _v("Swim", "游泳", "Splash and swim along!", "img:v20/swim.png"),
            _v("Climb", "攀爬", "Climb up carefully!", "img:v20/climb.png"),
            _v("Ride", "骑车", "Ride a bike outside!", "img:v20/ride.png"),
            _v("Fly", "飞翔", "Soar high like a bird!", "img:v20/fly.png"),
            _v("Sit", "坐下", "Sit quietly on a chair!", "img:v20/sit.png"),
            _v("Stand", "站立", "Stand up tall and proud!", "img:v20/stand.png"),
            # Unit 2: Daily Routines
            _v("Sleep", "睡觉", "Close eyes and sleep well!", "img:v20/sleep.png"),
            _v("Wake", "起床", "Stretch and wake up bright!", "img:v20/wake.png"),
            _v("Eat", "吃东西", "Chew your yummy food!", "img:v20/eat.png"),
            _v("Drink", "喝水", "Take a fresh cool sip!", "img:v20/drink.png"),
            _v("Cook", "做饭", "Stir a tasty warm meal!", "img:v20/cook.png"),
            _v("Wash", "洗手", "Wash hands with bubbles!", "img:v20/wash.png"),
            _v("Brush", "刷牙", "Brush up and down cleanly!", "img:v20/brush.png"),
            _v("Read", "看书", "Open a fun story book!", "img:v20/read.png"),
            _v("Write", "写字", "Write neatly with a pen!", "img:v20/write.png"),
            _v("Draw", "画画", "Draw a colorful picture!", "img:v20/draw.png"),
            # Unit 3: Expressing
            _v("Sing", "唱歌", "Sing a sweet happy song!", "img:v20/sing.png"),
            _v("Listen", "倾听", "Cup your ear and listen!", "img:v20/listen.png"),
            _v("Speak", "说话", "Speak clearly and kindly!", "img:v20/speak.png"),
            _v("Look", "观看", "Look closely all around!", "img:v20/look.png"),
            _v("Laugh", "大笑", "Haha, laugh with joy!", "img:v20/laugh.png"),
            _v("Cry", "哭泣", "Wipe away little tears!", "img:v20/cry.png"),
            _v("Kiss", "亲亲", "Send a sweet little kiss!", "img:v20/kiss.png"),
            _v("Hug", "拥抱", "Give a warm big hug!", "img:v20/hug.png"),
            _v("Clap", "拍手", "Clap your hands together!", "img:game/clap_hands.png"),
            _v("Wave", "挥手", "Wave hello and goodbye!", "img:v20/wave.png"),
            # Unit 4: Playing & Helping
            _v("Point", "指一指", "Point right at the answer!", "img:v20/point.png"),
            _v("Throw", "投掷", "Toss the ball gently!", "img:v20/throw.png"),
            _v("Kick", "踢球", "Kick the soccer ball!", "img:v20/kick.png"),
            _v("Cut", "剪纸", "Snip paper with scissors!", "img:v20/cut.png"),
            _v("Build", "搭建", "Stack blocks up high!", "img:v20/build.png"),
            _v("Think", "思考", "Hmm, think of an answer!", "img:v20/think.png"),
            _v("Plant", "种植", "Water a growing seed!", "img:v20/plant.png"),
            _v("Clean", "打扫", "Tidy up the playroom!", "img:v20/clean.png"),
            _v("Open", "打开", "Open the box to peek!", "img:v20/open.png"),
            _v("Play", "玩耍", "Have fun playing games!", "img:v20/play.png"),
        ),
    ),

    # ------------------------------------------------------------------ 12. Feelings & Opposites (30)
    CategorySpec(
        order=12,
        pack_id="12_feelings",
        slug="feelings",
        title_en="Feelings & More",
        title_zh="心情反义",
        cover_art="img:v20/happy.png",
        intro_en="Feelings and opposites! Happy or sleepy, hot or cold!",
        words=(
            # Unit 1: Feelings
            _adj("Happy", "开心", "Big bright smiling face!", "img:v20/happy.png"),
            _adj("Sad", "难过", "A little frown and sigh!", "img:v20/sad.png"),
            _adj("Angry", "生气", "Take a breath to calm down!", "img:v20/angry.png"),
            _adj("Scared", "害怕", "It's okay, I am with you!", "img:v20/scared.png"),
            _adj("Surprised", "惊讶", "Whoa, what a big surprise!", "img:v20/surprised.png"),
            _adj("Sleepy", "困倦", "Yawn, time for a nap!", "img:v20/sleepy.png"),
            _adj("Shy", "害羞", "Rosy cheeks, feeling shy!", "img:v20/shy.png"),
            _adj("Proud", "骄傲", "Yay, I did it myself!", "img:v20/proud.png"),
            _adj("Silly", "调皮", "Making a funny silly face!", "img:v20/silly.png"),
            _adj("Loved", "被爱", "Wrapped in warm hearts!", "img:v20/loved.png"),
            # Unit 2: Hot/Cold, Big/Small, Fast/Slow
            _adj("Hot", "热", "Hot like summer sunshine!", "img:v20/hot.png"),
            _adj("Cold", "冷", "Brrr, chilly icy cold!", "img:v20/cold.png"),
            _adj("Big", "大", "Big like a giant elephant!", "img:v20/big.png"),
            _adj("Small", "小", "Small like a tiny ant!", "img:v20/small.png"),
            _adj("Tall", "高", "Tall like a long giraffe!", "img:v20/tall.png"),
            _adj("Short", "矮", "Short like a little turtle!", "img:v20/short.png"),
            _adj("Fast", "快", "Fast like a zooming rocket!", "img:v20/fast.png"),
            _adj("Slow", "慢", "Slow like a cozy snail!", "img:v20/slow.png"),
            _adj("Heavy", "重", "Heavy like an iron weight!", "img:v20/heavy.png"),
            _adj("Light", "轻", "Light like a soft feather!", "img:v20/light.png"),
            # Unit 3: Everyday Opposites
            _adj("Quiet", "安静", "Shhh, whisper softly!", "img:v20/quiet.png"),
            _adj("Loud", "大声", "Loud megaphone sound!", "img:v20/loud.png"),
            _adj("Bright", "明亮", "Shining bright and clear!", "img:v20/bright.png"),
            _adj("Dark", "黑暗", "Cozy starry dark night!", "img:v20/dark.png"),
            _adj("Wet", "湿润", "Splashing water drops!", "img:v20/wet.png"),
            _adj("Dry", "干燥", "Warm dry sunny desert!", "img:v20/dry.png"),
            _adj("Strong", "强壮", "Strong muscles, lift high!", "img:v20/strong.png"),
            _adj("Sweet", "香甜", "Sweet like honey and cake!", "img:v20/sweet.png"),
            _adj("Full", "满的", "Battery full to the top!", "img:v20/full.png"),
            _adj("Empty", "空的", "Time to charge back up!", "img:v20/empty.png"),
        ),
    ),

    # ------------------------------------------------------------------ 13. School & Art (30)
    CategorySpec(
        order=13,
        pack_id="13_school_art",
        slug="school_art",
        title_en="School & Art",
        title_zh="学校文具",
        cover_art="img:v20/book.png",
        intro_en="School and art! Let's read, draw, and explore!",
        words=(
            # Unit 1: Books & Writing
            _w("Book", "书本", "Open a colorful story book!", "img:v20/book.png"),
            _w("Notebook", "笔记本", "Write notes on clean pages!", "img:v20/notebook.png"),
            _w("Pencil", "铅笔", "Sharpen your wooden pencil!", "img:v20/pencil.png"),
            _w("Pen", "钢笔", "Smooth ink fountain pen!", "img:v20/pen.png"),
            _w("Crayon", "蜡笔", "Color bright with crayons!", "img:v20/crayon.png"),
            _w("Paintbrush", "画笔", "Dip in paint and swirl!", "img:v20/paintbrush.png"),
            _w("Palette", "调色盘", "Mix pretty paint colors!", "img:v20/palette.png"),
            _w("Ruler", "直尺", "Measure straight and neat!", "img:v20/ruler.png"),
            _w("Scissors", "剪刀", "Cut shapes safely!", "img:v20/scissors.png"),
            _w("Paperclip", "回形针", "Hold papers neatly together!", "img:v20/paperclip.png"),
            # Unit 2: Desk & Craft
            _w("Pushpin", "图钉", "Pin art up on the board!", "img:v20/pushpin.png"),
            _w("Folder", "文件夹", "Keep drawings inside safe!", "img:v20/folder.png"),
            _w("Clipboard", "写字板", "Clip a checklist on top!", "img:v20/clipboard.png"),
            _w("Page", "书页", "Turn to the next page!", "img:v20/page.png"),
            _w("Envelope", "信封", "Seal a letter for a friend!", "img:v20/envelope.png"),
            _w("Mailbox", "信箱", "Check if mail arrived!", "img:v20/mailbox.png"),
            _w("Newspaper", "报纸", "Read the morning news!", "img:v20/newspaper.png"),
            _w("Ticket", "门票", "Show your ticket to enter!", "img:v20/ticket.png"),
            _w("Bookmark", "书签", "Save your place to read!", "img:v20/bookmark.png"),
            _w("Label", "标签", "Write your name on a tag!", "img:v20/label.png"),
            # Unit 3: Science & Awards
            _w("Globe", "地球仪", "Spin the whole wide world!", "img:v20/globe.png"),
            _w("Abacus", "算盘", "Slide beads to count!", "img:v20/abacus.png"),
            _w("Magnet", "磁铁", "Pulls metal clips right in!", "img:v20/magnet.png"),
            _w("Microscope", "显微镜", "See tiny hidden wonders!", "img:v20/microscope.png"),
            _w("Telescope", "望远镜", "Look up at distant stars!", "img:v20/telescope.png"),
            _w("Magnifier", "放大镜", "Zoom in to find clues!", "img:v20/magnifier.png"),
            _w("Bell", "铃铛", "Ding dong, class begins!", "img:game/inst_bell.png"),
            _w("Trophy", "奖杯", "A shining winner's cup!", "img:v20/trophy.png"),
            _w("Medal", "奖牌", "Proud medal around your neck!", "img:v20/medal.png"),
            _w("Grad Cap", "博士帽", "Smart learner graduation hat!", "img:v20/grad_cap.png"),
        ),
    ),

    # ------------------------------------------------------------------ 14. Sports & Music (30)
    CategorySpec(
        order=14,
        pack_id="14_sports_music",
        slug="sports_music",
        title_en="Sports & Music",
        title_zh="运动音乐",
        cover_art="img:v20/soccer.png",
        intro_en="Sports and music! Kick the ball and play a beat!",
        words=(
            # Unit 1: Ball Sports
            _w("Soccer", "足球", "Goal! Kick the soccer ball!", "img:v20/soccer.png"),
            _w("Basketball", "篮球", "Bounce and shoot the hoop!", "img:v20/basketball.png"),
            _w("Baseball", "棒球", "Swing the bat and hit!", "img:v20/baseball.png"),
            _w("Tennis", "网球", "Hit over the net, pop!", "img:v20/tennis.png"),
            _w("Volleyball", "排球", "Bump and set up high!", "img:v20/volleyball.png"),
            _w("Football", "橄榄球", "Throw a long spiral pass!", "img:v20/football.png"),
            _w("Bowling", "保龄球", "Roll and knock down pins!", "img:v20/bowling.png"),
            _w("Badminton", "羽毛球", "Tap the shuttlecock high!", "img:v20/badminton.png"),
            _w("Ping Pong", "乒乓球", "Quick ping pong back and forth!", "img:v20/ping_pong.png"),
            _w("Golf", "高尔夫", "Tap the ball into the hole!", "img:v20/golf.png"),
            # Unit 2: Outdoor Fun & Games
            _w("Ice Skate", "冰鞋", "Glide smoothly on the ice!", "img:v20/ice_skate.png"),
            _w("Ski", "滑雪", "Whoosh down snowy hills!", "img:v20/ski.png"),
            _w("Kite", "风筝", "Fly your kite in the breeze!", "img:v20/kite.png"),
            _w("Yo-Yo", "悠悠球", "Down and up spins the yo-yo!", "img:v20/yo_yo.png"),
            _w("Puzzle", "拼图", "Snap the puzzle pieces in!", "img:v20/puzzle.png"),
            _w("Chess", "国际象棋", "Move a clever chess piece!", "img:v20/chess.png"),
            _w("Dice", "骰子", "Roll the dice and count!", "img:v20/dice.png"),
            _w("Target", "靶心", "Aim right for the bullseye!", "img:v20/target.png"),
            _w("Sled", "雪橇", "Zoom down a snowy slope!", "img:v20/sled.png"),
            _w("Boomerang", "回旋镖", "Toss and watch it come back!", "img:v20/boomerang.png"),
            # Unit 3: Musical Instruments
            _w("Drum", "小鼓", "Boom boom, beat the drum!", "img:game/inst_drum.png"),
            _w("Piano", "钢琴", "Play black and white keys!", "img:game/inst_piano.png"),
            _w("Guitar", "吉他", "Strum a sunny guitar tune!", "img:game/inst_guitar.png"),
            _w("Violin", "小提琴", "Sweet bow on violin strings!", "img:game/inst_violin.png"),
            _w("Trumpet", "小号", "Toot toot, shiny trumpet!", "img:game/inst_trumpet.png"),
            _w("Saxophone", "萨克斯", "Smooth jazzy saxophone!", "img:v20/saxophone.png"),
            _w("Accordion", "手风琴", "Squeeze to play cheerful music!", "img:v20/accordion.png"),
            _w("Microphone", "麦克风", "Sing loudly on stage!", "img:v20/microphone.png"),
            _w("Headphones", "耳机", "Listen to music cozy!", "img:v20/headphones.png"),
            _w("Music Note", "音符", "Happy melodies in the air!", "img:v20/music_note.png"),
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
            _w("Doctor", "医生", "Kind doctor helps us heal!", "img:v20/doctor.png"),
            _w("Teacher", "老师", "Teacher helps us learn new things!", "img:v20/teacher.png"),
            _w("Police", "警察", "Keeps our neighborhood safe!", "img:v20/police.png"),
            _w("Firefighter", "消防员", "Brave helper puts out fires!", "img:v20/firefighter.png"),
            _w("Chef", "厨师", "Cooks delicious healthy food!", "img:v20/chef.png"),
            _w("Farmer", "农民", "Grows fresh fruits and corn!", "img:v20/farmer.png"),
            _w("Artist", "画家", "Paints colorful masterpieces!", "img:v20/artist.png"),
            _w("Singer", "歌手", "Sings sweet songs on stage!", "img:v20/singer.png"),
            _w("Pilot", "飞行员", "Flies airplanes through clouds!", "img:v20/pilot.png"),
            _w("Astronaut", "宇航员", "Explores stars in outer space!", "img:v20/astronaut.png"),
            # Unit 2: More Roles & Fantasy
            _w("Scientist", "科学家", "Discovers how things work!", "img:v20/scientist.png"),
            _w("Builder", "建筑师", "Builds strong safe houses!", "img:v20/builder.png"),
            _w("Judge", "法官", "Fair and wise in court!", "img:v20/judge.png"),
            _w("Detective", "侦探", "Finds clues with a magnifier!", "img:v20/detective.png"),
            _w("Princess", "公主", "Kind princess in a story!", "img:v20/princess.png"),
            _w("Prince", "王子", "Brave prince on a quest!", "img:v20/prince.png"),
            _w("Fairy", "小仙女", "Sparkling magic fairy wings!", "img:v20/fairy.png"),
            _w("Robot", "机器人", "Beep boop, clever helper!", "img:v20/robot.png"),
            _w("Superhero", "超级英雄", "Flies in to lend a hand!", "img:v20/superhero.png"),
            _w("Wizard", "魔法师", "Waves a starry magic wand!", "img:v20/wizard.png"),
            # Unit 3: Places Around Town
            _w("School", "学校", "Learn and play with friends!", "img:v20/school.png"),
            _w("Hospital", "医院", "Where doctors care for us!", "img:v20/hospital.png"),
            _w("Castle", "城堡", "Tall storybook stone castle!", "img:v20/castle.png"),
            _w("Factory", "工厂", "Makes toys and useful goods!", "img:v20/factory.png"),
            _w("Bank", "银行", "Keeps savings safe inside!", "img:v20/bank.png"),
            _w("Hotel", "酒店", "Cozy room when traveling!", "img:v20/hotel.png"),
            _w("Shop", "商店", "Buy fresh snacks and toys!", "img:v20/shop.png"),
            _w("Park", "公园", "Green trees and sunny paths!", "img:v20/park.png"),
            _w("Circus", "马戏团", "Big striped tent of fun!", "img:v20/circus.png"),
            _w("Bridge", "大桥", "Crosses safely over rivers!", "img:v20/bridge.png"),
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
            p = (ROOT / "assets" / "game_art" / rel[5:]) if rel.startswith("game/") else (ROOT / "assets" / "english_art" / rel)
            if not rel or not p.is_file():
                errors.append(f"{ctx}: missing illustration {p}")
            return
        if spec.startswith("color:"):
            parts = spec.split(":", 2)
            if len(parts) != 3:
                errors.append(f"{ctx}: malformed color spec {spec!r}")
                return
            ref = parts[2]
            if ref.startswith("img:"):
                check_art(ref, ctx)
                return
            hex_code = ref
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
