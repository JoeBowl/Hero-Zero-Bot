import urllib
import requests
import datetime
import hashlib
import json
import time
import math
from functools import reduce
import operator
import src.config as config

if config.solve_treasure_event:
    from scipy.optimize import lsq_linear
    import numpy as np
    import random

def get_current_energy(autoLoginUser_file):
    with open(autoLoginUser_file, 'r') as file:
        data = json.load(file)

    return data["data"]["character"]["quest_energy"]

def get_active_quest_id(autoLoginUser_file):
    with open(autoLoginUser_file, 'r') as file:
        data = json.load(file)

    return data["data"]["character"]["active_quest_id"]

def get_stats(character):
    return (
        character["stat_total_stamina"] +
        character["stat_total_strength"] +
        character["stat_total_critical_rating"] +
        character["stat_total_dodge_rating"]
    )

def get_energy_refill_cost(level, energy_refilled_today, contants_data):
    cost_factors = [
        contants_data["quest_energy_refill1_cost_factor"],
        contants_data["quest_energy_refill2_cost_factor"],
        contants_data["quest_energy_refill3_cost_factor"],
        contants_data["quest_energy_refill4_cost_factor"],
        contants_data["quest_energy_refill5_cost_factor"],
        contants_data["quest_energy_refill6_cost_factor"],
        contants_data["quest_energy_refill7_cost_factor"],
        contants_data["quest_energy_refill8_cost_factor"]
    ]
    c = {
        "base": contants_data["coins_per_time_base"],
        "scale": contants_data["coins_per_time_scale"],
        "level_scale": contants_data["coins_per_time_level_scale"],
        "level_exp": contants_data["coins_per_time_level_exp"]
    }
    tier = energy_refilled_today // contants_data["quest_energy_refill_amount"]
    tier = min(tier, len(cost_factors) - 1)

    base = round(c["base"] + c["scale"] * (c["level_scale"] * level) ** c["level_exp"], 3)
    
    return round(cost_factors[tier] * base)
    
def get_energy_voucher(autoLoginUser_file):
    user_vouchers = get_json_value(autoLoginUser_file, "data.user_vouchers")
    
    for voucher in user_vouchers:
        rewards_raw = voucher.get("rewards", "{}")
        
        try:
            rewards = json.loads(rewards_raw)
        except (json.JSONDecodeError, TypeError):
            continue  # skip invalid entries
        
        # Check if there's exactly one reward and it's "quest_energy"
        if len(rewards) == 1 and "quest_energy" in rewards:
            return voucher
    
    return None

def print_league_rewards(autoLoginUser_file, verbose=False):
    with open(autoLoginUser_file, 'r') as f:
        data = json.load(f)
    
    my_id = data["data"]["character"]["id"]
    
    if my_id == data["data"]["league_fight"]["character_a_id"]:
        me = "a"
    elif my_id == data["data"]["league_fight"]["character_b_id"]:
        me = "b"
    else:
        raise RuntimeError("get_duel_rewards: Im none?")
    
    winner = data["data"]["battle"]["winner"]
    rewards = json.loads(data["data"]["league_fight"][f"character_{me}_rewards"])
    opponent_name = data["data"]["opponent"]["name"]
    
    if verbose:
        if winner == me:
            print(f"League fight won against {opponent_name}. Rewards: {rewards}")
        else:
            print(f"League fight lost against {opponent_name}. Rewards: {rewards}")
    
    return winner == me, rewards

def print_duel_rewards(autoLoginUser_file, verbose=False):
    with open(autoLoginUser_file, 'r') as f:
        data = json.load(f)
    
    my_id = data["data"]["character"]["id"]
    
    if my_id == data["data"]["duel"]["character_a_id"]:
        me = "a"
    elif my_id == data["data"]["duel"]["character_b_id"]:
        me = "b"
    else:
        raise RuntimeError("get_duel_rewards: Im none?")
    
    winner = data["data"]["battle"]["winner"]
    rewards = json.loads(data["data"]["duel"][f"character_{me}_rewards"])
    opponent_name = data["data"]["opponent"]["name"]
    
    if verbose:
        if winner == me:
            print(f"Duel won against {opponent_name}. Rewards: {rewards}")
        else:
            print(f"Duel lost against {opponent_name}. Rewards: {rewards}")
    
    return winner == me, rewards

def get_opponents_in_my_guild(autoLoginUser_file, opponents):
    if get_json_value(autoLoginUser_file, "data.character.guild_id") == 0:
        return []

    opponents_names = {
        opponent["name"] for opponent in opponents
    }

    guild_members_names = {
        member["name"] for member in get_json_value(autoLoginUser_file, "data.guild_members")
    }

    return list(opponents_names & guild_members_names)

def get_best_quest(autoLoginUser_file, constants_file, weights, quest_type = "data.quests", max_energy=1e10, verbose=False):
    items = get_json_value(autoLoginUser_file, "data.items")
    
    with open(constants_file, "r", encoding="utf-8") as f:
        contants_data = json.load(f)
    
    best_quest = {
        "id": None,
        "energy_cost": 999,
        "rewards": "{\"coins\":0,\"xp\":0}",
        "fight_difficulty": 0,
        "score": 0
    }

    if verbose:
        print(f"{'ID':<8} {'Cost':<8} {'Diff':<6} {'Score':<7} {'Rewards':<15}")
        print("-" * 100)

    # Loop through each quest in the JSON data
    for quest in get_json_value(autoLoginUser_file, quest_type):
        quest_id = quest["id"]
        quest_cost = quest["energy_cost"]
        rewards = json.loads(quest["rewards"])

        if quest_cost == 0:
            quest_cost = 1e-6

        score = 0
        for key, value in rewards.items():            
            # Compute score for item upgrade and new item
            if key == "item":
                upgrade_value = get_upgrade_value(value, autoLoginUser_file, contants_data, verbose=False)
                score += max(0, upgrade_value) * weights.get(("item", None), 0)
                
                if is_new_item(value, items, autoLoginUser_file):
                    score += weights[("new_item", None)]
                continue
            
            # Compute score for stackable rewards (xp, coins...)
            if isinstance(value, (int, float)) or str(value).isdigit():
                value = int(value)
                weight_key = (key, None)
                score += value * weights.get(weight_key, 0)

            # Compute score for non-stackable rewards
            elif isinstance(value, str):
                if (key, value) in weights:
                    score += weights[(key, value)]
                elif (key, None) in weights:
                    score += weights[(key, None)]

            # Unknown -> wait for further inspection
            if (key, value) not in weights and (key, None) not in weights:
                raise RuntimeError(
                    f"{quest_id:<8} {quest_cost:<8.0f} {score:<7.2f} {rewards}\n"
                    f"Reward weight not defined for key={key}, value={value}"
                )

        # Weighted score
        score = score / (quest_cost*60)

        # Add quest type multiplier
        fight_difficulty = quest["fight_difficulty"]
        difficulty_keys = {
            0: ("timer", None),
            1: ("fight_difficulty_1", None),
            2: ("fight_difficulty_2", None),
            3: ("fight_difficulty_3", None)
        }
        score *= weights[difficulty_keys[fight_difficulty]]

        if verbose:
            print(f"{quest_id:<8} {quest_cost:<8.0f} {fight_difficulty:<6} {score:<7.2f} {rewards}")
        
        if quest["energy_cost"] > max_energy:
            continue
        
        if score > best_quest["score"]:
            best_quest = quest.copy()
            best_quest["score"] = score

    if verbose:
        print(f"Best quest: {best_quest['id']} | Cost: {best_quest['energy_cost']} energy | "
              f"Difficulty: {best_quest['fight_difficulty']} | Rewards: {best_quest['rewards']}")

    return best_quest

def is_new_item(value, items, autoLoginUser_file):
    owned_items = get_json_value(autoLoginUser_file, "data.owned_items")
    
    identifier = next(
        (item["identifier"] for item in items if item["id"] == value),
        None
    )
    
    if identifier is None:
        raise ValueError(f"is_new_item: Item with id {value} not found in items")
    
    found = any(
        owned_item["identifier"] == identifier
        for owned_item in owned_items
    )
    
    return not found

def score_state(autoLoginUser_file, contants_data, override_item=None):
    # VALID_SLOTS definition
    VALID_SLOTS = {
        "mask_item_id",
        "cape_item_id",
        "suit_item_id",
        "belt_item_id",
        "boots_item_id",
        "weapon_item_id",
        "gadget_item_id",
    }
    
    inventory = get_json_value(autoLoginUser_file, "data.inventory")
    items = get_json_value(autoLoginUser_file, "data.items")
    
    # Fetch character stats directly
    character_data = get_json_value(autoLoginUser_file, "data.character")
    characters_stats = [
        character_data["stat_base_stamina"],
        character_data["stat_base_strength"],
        character_data["stat_base_critical_rating"],
        character_data["stat_base_dodge_rating"],
    ]

    equipped = []
    set_counts = {}

    # Build equipped items and set counts
    for slot, item_id in inventory.items():
        if slot not in VALID_SLOTS:
            continue

        if not item_id or item_id <= 0:
            continue

        item = next((i for i in items if i["id"] == item_id), None)
        if item:
            equipped.append(item)

    # Simulate the swap with the override item if needed
    if override_item:
        equipped = [
            override_item if i["type"] == override_item["type"] else i
            for i in equipped
        ]
        if override_item["type"] not in [i["type"] for i in equipped]:
            equipped.append(override_item)

    # Build set counts inside the state
    for item in equipped:
        template = contants_data["item_templates"].get(item['identifier'])
        if not template:
            continue
        set_id = template.get("item_set_identifier")

        if set_id:
            set_counts[set_id] = set_counts.get(set_id, 0) + 1

    total = 0

    # Add base stats for each equipped item
    for item in equipped:
        total += (
            item.get("stat_stamina", 0) +
            item.get("stat_strength", 0) +
            item.get("stat_critical_rating", 0) +
            item.get("stat_dodge_rating", 0)
        )

    # Add set bonuses once per set
    for set_id, count in set_counts.items():
        bonuses = contants_data["item_set_templates"][set_id]["bonus"]

        for threshold, bonus in bonuses.items():
            if count >= int(threshold):
                idx = bonus["type"] - 1
                if 0 <= idx < len(characters_stats):
                    total += int(math.floor(bonus["value"] * characters_stats[idx]))

    return total

def get_upgrade_value(item_id, autoLoginUser_file, contants_data, verbose=False):
    items = get_json_value(autoLoginUser_file, "data.items")
    
    reward_item = next((i for i in items if i["id"] == item_id), None)
    
    if not reward_item:
        if verbose:
            print(f"Item with ID {item_id} not found!")
        return 0

    # current build
    current_score = score_state(autoLoginUser_file, contants_data)

    # simulated build with reward item
    new_score = score_state(autoLoginUser_file, contants_data, reward_item)
    
    # Calculate the score difference
    score_difference = new_score - current_score
    
    # if verbose:
    #     print("Item ID:", item_id)
    #     print(f"Current Score: {current_score}")
    #     print(f"New Score: {new_score}")
    #     print(f"Score Difference: {score_difference}")

    return score_difference

def start_quest(best_quest, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "startQuest",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "quest_id": str(best_quest["id"])
        },
        success_msg=(
            f"Quest {best_quest['id']} launched successfully. "
            f"XP: {best_quest['rewards']}, "
            f"Energy: {best_quest['duration']/60}"
        ),
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def check_for_quest_complete(request_file, body_file, autoLoginUser_file, cooldown=60, log_filepath=None, verbose=False):
    max_tries = 5
    for i in range(max_tries):
        response = check_for_quest_complete_request(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath)
        
        if not response['error']:  # handles None or ""
            break
        elif response['error'] == "errFinishNotYetCompleted":
            print(f"Quest not finished yet. Waiting {cooldown} seconds before retrying...")
            time.sleep(cooldown)
        elif response['error'] == "errFinishInvalidStatus":
            active_quest_id = get_active_quest_id(autoLoginUser_file)
            quests = get_json_value(autoLoginUser_file, "data.quests")
            
            active_quest_stage = next(
                (quest["stage"] for quest in quests if quest["id"] == active_quest_id),
                None
            )
            
            set_character_stage(active_quest_stage, request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
            time.sleep(5)
        else:
            raise RuntimeError(f"Unexpected error: {response['error']}")
    
    return response

def check_for_quest_complete_request(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "checkForQuestComplete",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "quest_id": "0"
        },
        success_msg="Quest completion verified",
        ignore_errors=["errFinishNotYetCompleted", "errFinishInvalidStatus"], 
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def claim_quest_rewards(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "claimQuestRewards",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "discard_item": "false",
            "refresh_inventory": "true"
        },
        # headers_override={"TE": "trailers"},
        success_msg="Quest reward successfully collected",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def buy_quest_energy(request_file, body_file, autoLoginUser_file, constants_file, log_filepath=None, verbose=False):
    player_level = get_json_value(autoLoginUser_file, "data.character.level")
    energy_refilled_today = get_json_value(autoLoginUser_file, "data.character.quest_energy_refill_amount_today")
    game_currency = get_json_value(autoLoginUser_file, "data.character.game_currency")
    
    with open(constants_file, "r", encoding="utf-8") as f:
        contants_data = json.load(f)
        
    energy_refill_cost = get_energy_refill_cost(player_level, energy_refilled_today, contants_data)
    print(
        f"Trying to buy energy!\n"
        f"Player level: {player_level} | Energy refilled today: {energy_refilled_today} | Game currency: {game_currency} | Refill cost: {energy_refill_cost}"
    )
    
    if energy_refilled_today >= contants_data["quest_max_refill_amount_per_day"]:
        print("Energy refill limit reached!")
        return {"data": "", "error": "refillLimitReached"}
    
    if game_currency < energy_refill_cost:
        print("Not enough currency to refill energy!")
        return {"data": "", "error": "refillLimitReached"}
        
    response = buy_quest_energy_request(request_file, body_file, autoLoginUser_file, log_filepath, verbose)
    
    current_quest_energy = get_current_energy(autoLoginUser_file)
    print("quest_energy:", current_quest_energy)
    
    return response

def buy_quest_energy_request(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "buyQuestEnergy",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "use_premium": "false"
        },
        success_msg="Quest energy purchased successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def claim_free_treasure_reveal_items(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "claimFreeTreasureRevealItems",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Free treasure reveal items claimed successfully",
        ignore_errors=["errClaimFreeTreasureRevealItemsCooldownActive"], 
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def assign_treasure_event(treasure_event_id, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "assignTreasureEvent",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "treasure_event_id": str(treasure_event_id)
        },
        success_msg="Treasure event assigned successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def collect_hideout_room(request_file, body_file, autoLoginUser_file, cooldown=0.75, log_filepath=None, verbose=False):
    def is_collectible(room, collected_ids, target_ids):
        return (
            room.get("id") not in collected_ids
            and room.get("identifier") in target_ids
            and room.get("status") == 6
        )
    hideout_rooms = get_json_value(autoLoginUser_file, "data.hideout_rooms")
    rooms_to_collect = {"main_building", "stone_production", "glue_production", "xp_production"}
    collected_room_ids = set()
                
    # Retry logic for collecting hideout rooms in case of failure
    retries = 0
    max_retries = 2
    while retries < max_retries:
        hideout_rooms = get_json_value(autoLoginUser_file, "data.hideout_rooms")

        for hideout_room in hideout_rooms:
            room_id = hideout_room.get("id")
            room_identifier = hideout_room.get("identifier")

            if not is_collectible(hideout_room, collected_room_ids, rooms_to_collect):
                continue
            
            if hideout_room.get("current_resource_amount") == 0 and room_identifier != "xp_production":
                collected_room_ids.add(room_id)
                continue

            response = collect_hideout_room_request(room_id, request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=False)
            if verbose:
                print(f"Hideout room {room_id}: {room_identifier} successfully collected")

            error = response.get("error")
            if error == "errCollectActivityResultInvalidStatus":
                print(f"Error '{error}' for room {room_id}. Refreshing state...")
                request_user_info(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
                break  # re-scan fresh snapshot next iteration
            else:
                collected_room_ids.add(room_id)

            time.sleep(cooldown)  # Sleep after successful collection
        
        remainings = any(is_collectible(room, collected_room_ids, rooms_to_collect) for room in hideout_rooms)
        if not remainings:
            break

        retries += 1
    
    if remainings:
        raise RuntimeError("Max retries reached. Could not collect all hideout rooms.")
    
    if verbose:
        print("All hideout rooms collected successfully.")

def collect_hideout_room_request(hideout_room_id, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "collectHideoutRoomActivityResult", 
        request_file, 
        body_file, 
        autoLoginUser_file, 
        custom_body={
            "hideout_room_id": str(hideout_room_id),
            "collect": "true"
        },
        success_msg=f"Hideout room {hideout_room_id} successfully collected",
        ignore_errors=["errCollectActivityResultInvalidStatus"], 
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def get_user_vouchers_request(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    with open(request_file, 'r') as f:
        raw_request = f.read()
    parsed_request = parse_request_with_body(raw_request, body_file)

    response = perform_request(
        "getStreamMessages",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "stream_type": "v",
            "stream_id": parsed_request["body"]["existing_user_id"],
            "start_message_id": "0"
        },
        success_msg="User vouchers retrieved successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def redeem_voucher_request(voucher_code, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    response = perform_request(
        "redeemVoucher",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "code": str(voucher_code)
        },
        success_msg="Voucher redeemed successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )
    return response

def redeem_energy_voucher(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    if verbose:
        print("Trying to redeem voucher")
    
    # Step 1: Try to get vouchers from local file
    user_vouchers = get_json_value(autoLoginUser_file, "data.user_vouchers")
    if user_vouchers is None:
        user_vouchers = []

    # Step 2: If no vouchers locally, fetch from server
    if not user_vouchers:
        if verbose:
            print("No vouchers found locally, fetching from server...")
        get_user_vouchers_request(request_file, body_file, autoLoginUser_file, log_filepath, verbose)
        user_vouchers = get_json_value(autoLoginUser_file, "data.user_vouchers")
        
    if user_vouchers is None:
        raise RuntimeError("redeem_energy_voucher: Unable to retrieve user vouchers from local file or server")
        
    if verbose:
        print(f"Found {len(user_vouchers)} vouchers")

    # Step 3: Find quest_energy voucher
    energy_voucher = None
    for voucher in user_vouchers:
        rewards_raw = voucher.get("rewards", "{}")
        try:
            rewards = json.loads(rewards_raw)
        except (json.JSONDecodeError, TypeError):
            continue

        if isinstance(rewards, dict) and len(rewards) == 1 and "quest_energy" in rewards:
            energy_voucher = voucher
            break

    if not energy_voucher:
        if verbose:
            print("No quest_energy voucher found")
        return {"error": "noQuestEnergyVoucher"}

    # Step 4: Redeem the voucher
    voucher_code = energy_voucher.get("code")
    if not voucher_code:
        raise RuntimeError(f"redeem_energy_voucher: Unable to get voucher code for {energy_voucher}")

    if verbose:
        print(f"Redeeming quest_energy voucher: {voucher_code}")

    redeem_response = redeem_voucher_request(voucher_code, request_file, body_file, autoLoginUser_file, log_filepath, verbose)

    return redeem_response

def claim_daily_bonus_rewards(request_file, body_file, autoLoginUser_file, constants_file, log_filepath=None, verbose=False):     
    # Load rewards list
    daily_bonus_rewards = get_json_value(autoLoginUser_file, "data.daily_bonus_rewards")
    
    if not daily_bonus_rewards:
        return {"error": ""}
    
    response = {"error": ""}
    # Claim rewards
    for reward in daily_bonus_rewards:
        if reward["status"] == 1:
            response = claim_with_inventory_retry(claim_daily_bonus_reward, reward["id"], request_file, body_file, autoLoginUser_file, constants_file=constants_file, log_filepath=log_filepath, verbose=verbose)
            if response.get("error"):
                return response

    return response
def training_rewards(training):
    total = {}

    # Sum everything from rewards_star_X JSON
    for key in ["rewards_star_1", "rewards_star_2", "rewards_star_3"]:
        rewards = json.loads(training[key])
        for k, v in rewards.items():
            total[k] = total.get(k, 0) + v

    # Add explicit stat_points_star_X fields
    for key in ["stat_points_star_1", "stat_points_star_2", "stat_points_star_3"]:
        total["statPoints"] = total.get("statPoints", 0) + training.get(key, 0)

    return total

def get_best_training(autoLoginUser_file, constants_file, weights, check_energy=False, verbose=False):
    with open(constants_file, "r", encoding="utf-8") as f:
        contants_data = json.load(f)
    
    items = get_json_value(autoLoginUser_file, "data.items")

    best_training = {
        "id": None,
        "score": 0,
        "training_cost": 999
    }

    if verbose:
        print(f"{'ID':<8} {'Cost':<8} {'Score':<15} {'Rewards':<15}")
        print("-" * 85)

    # Loop through each quest in the JSON data
    for training in get_json_value(autoLoginUser_file, "data.trainings"):
        training_id = training["id"]
        training_cost = training["training_cost"]
        rewards = training_rewards(training)
        
        if training_cost == 0:
            training_cost = 1e-6
            
        score = 0
        for key, value in rewards.items():            
            # Compute score for item upgrade
            if key == "item":
                upgrade_value = get_upgrade_value(value, autoLoginUser_file, contants_data, verbose=verbose)
                score += max(0, upgrade_value) * weights.get(("item", None), 0)
                
                if is_new_item(value, items, autoLoginUser_file):
                    score += weights[("new_item", None)]
                continue
            
            # Compute score for stackable rewards (xp, coins...)
            if isinstance(value, (int, float)) or str(value).isdigit():
                value = int(value)
                weight_key = (key, None)
                score += value * weights.get(weight_key, 0)

            # Compute score for non-stackable rewards
            elif isinstance(value, str):
                if (key, value) in weights:
                    score += weights[(key, value)]
                elif (key, None) in weights:
                    score += weights[(key, None)]

            # Unknown -> wait for further inspection
            if (key, value) not in weights and (key, None) not in weights:
                raise RuntimeError(
                    f"{training_id:<8} {training_cost:<8.0f} {score:<15.2f} {rewards}\n"
                    f"Reward weight not defined for key={key}, value={value}"
                )
                
        # Weighted score
        score = score / (training_cost*100)
        
        if verbose:
            print(f"{training_id:<8} {training_cost:<8.0f} {score:<15.2f} {rewards}")
            
        # Skip if not enough energy
        if check_energy:
            training_energy = get_json_value(autoLoginUser_file, "data.character.training_energy")
            if training_cost > training_energy:
                continue
        
        if score > best_training["score"]:
            best_training = training.copy()
            best_training["score"] = score
    
    if verbose:
        print(f"Best Training: {best_training['id']} | Cost: {best_training['training_cost']} energy | Rewards: {training_rewards(best_training)}")
        
    return best_training

def is_there_a_worldboss_event_going_on(autoLoginUser_file):
    worldboss_event_id = get_json_value(autoLoginUser_file, "data.character.worldboss_event_id")
    worldboss_events = get_json_value(autoLoginUser_file, "data.worldboss_events")
    if worldboss_event_id == 0 or worldboss_events is None:
        return False
    
    for worldboss_event in worldboss_events:
        if worldboss_event["id"] != worldboss_event_id:
            continue
        
        status = worldboss_event["status"]
        if status != 1:
            return False
        
        worldboss_stage = worldboss_event["stage"]
        player_max_stage = get_json_value(autoLoginUser_file, "data.character.max_quest_stage")
        
        if worldboss_stage > player_max_stage:
            return False
        
        server_time = get_json_value(autoLoginUser_file, "data.server_time")
        worldboss_event_ts_start = worldboss_event["ts_start"]
        worldboss_event_ts_end = worldboss_event["ts_end"]
        
        if server_time < worldboss_event_ts_start or server_time > worldboss_event_ts_end:
            return False
        
        player_level = get_json_value(autoLoginUser_file, "data.character.level")
        worldboss_event_min_level = worldboss_event["min_level"]
        worldboss_event_max_level = worldboss_event["max_level"]
        
        if player_level < worldboss_event_min_level or player_level > worldboss_event_max_level:
            return False
    return True

def get_best_duel_opponent(autoLoginUser_file, opponents, reward_key, weak_threshold=800):
    candidates_weak = []
    candidates_same_team = []
    candidates_all = []

    opponents_in_my_guild = get_opponents_in_my_guild(autoLoginUser_file, opponents)

    my_stats = get_stats(get_json_value(autoLoginUser_file, "data.character"))

    for op in opponents:
        if op["name"].startswith("deleted"):
            continue

        op_stats = get_stats(op)
        is_guild = op["name"] in opponents_in_my_guild

        entry = op.copy()
        entry["stats"] = op_stats

        candidates_all.append(entry)

        if is_guild:
            candidates_same_team.append(entry)
        elif my_stats - op_stats >= weak_threshold:
            candidates_weak.append(entry)

    if not candidates_all:
        return None

    if candidates_weak:
        return max(candidates_weak, key=lambda x: x[reward_key])

    if candidates_same_team:
        return min(candidates_same_team, key=lambda x: x["stats"])

    return min(candidates_all, key=lambda x: x["stats"])

def claim_with_inventory_retry(claim_func, *args, constants_file=None, sell_common=None, sell_rare=None, sell_epic=None, log_filepath=None, verbose=False):
    if constants_file is None and len(args) >= 4:
        constants_file = args[-1]
        args = args[:-1]

    if constants_file is None:
        raise RuntimeError("claim_with_inventory_retry requires constants_file")

    if sell_common is None:
        sell_common = config.sell_common
    if sell_rare is None:
        sell_rare = config.sell_rare
    if sell_epic is None:
        sell_epic = config.sell_epic

    response = claim_func(*args, log_filepath=log_filepath, verbose=verbose)

    if response.get("error") == "errInventoryNoEmptySlot":
        if verbose:
            print("Inventory full. Selling items and retrying claim...")

        request_file = args[-3]
        body_file = args[-2]
        autoLoginUser_file = args[-1]

        sell_inventory_items(request_file, body_file, autoLoginUser_file, constants_file, sell_common=sell_common, sell_rare=sell_rare, sell_epic=sell_epic, log_filepath=log_filepath, verbose=verbose)

        response = claim_func(*args, log_filepath=log_filepath, verbose=verbose)

        if response.get("error"):
            raise RuntimeError(f"{claim_func.__name__} failed after inventory cleanup: {response['error']}")

    return response


def sell_inventory_items(request_file, body_file, autoLoginUser_file, constants_file, COOLDOWN=1800, sell_common=False, sell_rare=False, sell_epic=False, log_filepath=None, verbose=False):
    inventory = get_json_value(autoLoginUser_file, "data.inventory")
    items = get_json_value(autoLoginUser_file, "data.items")

    with open(constants_file, "r", encoding="utf-8") as f:
        contants_data = json.load(f)

    allowed_qualities = set()
    if sell_common:
        allowed_qualities.add(1)
    if sell_rare:
        allowed_qualities.add(2)
    if sell_epic:
        allowed_qualities.add(3)

    if not allowed_qualities:
        return COOLDOWN

    bag_item_ids = {
        value for key, value in inventory.items()
        if key.startswith("bag_item") and value not in (0, -1)
    }

    for item in items:
        if item["id"] not in bag_item_ids:
            continue

        if item.get("quality") not in allowed_qualities:
            continue

        upgrade_value = get_upgrade_value(item["id"], autoLoginUser_file, contants_data, verbose=False)
        if upgrade_value >= 0:
            continue

        sell_item_request(item["id"], request_file, body_file, autoLoginUser_file, verbose=False)

        if verbose:
            print(f"Sold item {item['id']} {item['identifier']} Total {upgrade_value}")

        time.sleep(0.2)

    return COOLDOWN

def linear_relaxation_probabilities(player_board, total_prizes, PRIZE_VALUE, UNREVEALED_VALUE):
    """
    Calculates a heuristic probability for each unrevealed cell to contain a prize
    using a linear relaxation approach with lsq_linear.
    """
    rows, cols = player_board.shape
    prizes_found = sum(
        1 for r in range(rows) for c in range(cols)
        if player_board[r][c] == PRIZE_VALUE
    )

    unrevealed_cells = []
    unrevealed_to_idx = {}
    idx_to_unrevealed = {}

    for r in range(rows):
        for c in range(cols):
            if player_board[r][c] == UNREVEALED_VALUE:
                idx = len(unrevealed_cells)
                unrevealed_cells.append((r, c))
                unrevealed_to_idx[(r, c)] = idx
                idx_to_unrevealed[idx] = (r, c)

    num_unrevealed = len(unrevealed_cells)
    if num_unrevealed == 0:
        return np.zeros_like(player_board, dtype=float)

    clue_equations = []

    for r in range(rows):
        for c in range(cols):
            if 0 <= player_board[r][c] <= 8:
                clue_value = player_board[r][c]
                known_prizes_around_clue = 0
                unrevealed_neighbors_indices = []

                for dr in [-1, 0, 1]:
                    for dc in [-1, 0, 1]:
                        if dr == 0 and dc == 0:
                            continue
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < rows and 0 <= nc < cols:
                            if player_board[nr][nc] == PRIZE_VALUE:
                                known_prizes_around_clue += 1
                            elif player_board[nr][nc] == UNREVEALED_VALUE:
                                if (nr, nc) in unrevealed_to_idx:
                                    unrevealed_neighbors_indices.append(unrevealed_to_idx[(nr, nc)])

                needed_prizes = clue_value - known_prizes_around_clue
                if unrevealed_neighbors_indices and 0 <= needed_prizes <= len(unrevealed_neighbors_indices):
                    clue_equations.append((unrevealed_neighbors_indices, needed_prizes))

    remaining_prizes = max(0, total_prizes - prizes_found)
    num_equations = len(clue_equations) + 1
    A = np.zeros((num_equations, num_unrevealed))
    b = np.zeros(num_equations)

    for i, (indices, rhs) in enumerate(clue_equations):
        for idx in indices:
            A[i, idx] = 1
        b[i] = rhs

    A[num_equations - 1, :] = 1
    b[num_equations - 1] = min(remaining_prizes, num_unrevealed)

    res = lsq_linear(A, b, bounds=(0, 1))

    probability_board = np.zeros_like(player_board, dtype=float)
    for idx, prob_value in enumerate(res.x):
        r, c = idx_to_unrevealed[idx]
        probability_board[r][c] = prob_value

    return probability_board

def suggest_next_move(player_board, total_prizes, PRIZE_VALUE, UNREVEALED_VALUE, randomize_best=True, tolerance=0.005):
    """
    Calculates prize probabilities and suggests an unrevealed cell with the highest probability.
    Returns (r, c, probability, cell_probabilities).
    """
    cell_probabilities = linear_relaxation_probabilities(player_board, total_prizes, PRIZE_VALUE, UNREVEALED_VALUE)

    unrevealed_mask = (player_board == UNREVEALED_VALUE)
    if not np.any(unrevealed_mask):
        return None, None, 0.0, np.zeros_like(player_board, dtype=float)

    masked_probs = np.where(unrevealed_mask, cell_probabilities, -1.0)
    max_prob = float(np.max(masked_probs))

    if max_prob <= 0:
        unrevealed_coords = np.argwhere(unrevealed_mask)
        r_chosen, c_chosen = random.choice(unrevealed_coords.tolist())
        return int(r_chosen), int(c_chosen), 0.0, cell_probabilities

    if randomize_best:
        candidate_cells = np.argwhere(unrevealed_mask & (np.abs(cell_probabilities - max_prob) <= tolerance))
        r_chosen, c_chosen = random.choice(candidate_cells.tolist())
    else:
        r_chosen, c_chosen = np.unravel_index(np.argmax(masked_probs), masked_probs.shape)

    return int(r_chosen), int(c_chosen), max_prob, cell_probabilities

def _collect_pending_treasure_rewards(current_level, cells_info, request_file, body_file, autoLoginUser_file, constants_filepath, log_filepath=None, verbose=False):
    if not isinstance(cells_info, dict):
        return
    for cell_data in list(cells_info.values()):
        if not isinstance(cell_data, dict):
            continue
        if cell_data.get("type") == 2 and not cell_data.get("collected", True):
            x = cell_data["x"]
            y = cell_data["y"]
            if verbose:
                print(f"Collecting pending treasure reward at ({x}, {y})...")
            claim_with_inventory_retry(
                collect_treasure_cell_reward,
                current_level, x, y, False,
                request_file, body_file, autoLoginUser_file,
                constants_file=constants_filepath,
                log_filepath=log_filepath,
                verbose=verbose
            )

def display_probabilities_board(probabilities):
    """
    Prints the probability board in a readable format.
    Expects a NumPy array.
    """

    if probabilities.size == 0:
        print("No probabilities to display.")
        return

    rows, cols = probabilities.shape
    w = 7
    row_w = max(2, len(str(rows)) + 1)

    print(' '.join([' ' * row_w] + [str(c).center(w) for c in range(cols)]))
    print(' '.join(['-' * row_w] + ['-' * w for _ in range(cols)]))

    for r in range(rows):
        row = [f'{str(r).rjust(row_w - 1)}|'] + [
            ' '.center(w) if probabilities[r, c] <= 0 else f'{probabilities[r, c]:.3f}'.center(w)
            for c in range(cols)
        ]
        print(' '.join(row))
    print()
    
def solve_treasure_event(request_file, body_file, autoLoginUser_file, constants_filepath, log_filepath=None, verbose=False):
    PRIZE_VALUE = 9
    UNREVEALED_VALUE = -1

    while True:
        treasure_event = get_json_value(autoLoginUser_file, "data.treasure_event")
        if not treasure_event:
            print("No treasure_event data found.")
            return config.TIMERS["TREASURE_EVENT_CHECK_RETRY"]

        current_time = int(time.time())
        reveal_items = treasure_event.get("event_reveal_items") or 0
        ts_reveal_item_collected = treasure_event.get("ts_reveal_item_collected") or 0
        treasure_reveal_item_cooldown = get_json_value(constants_filepath, "event_treasure_free_reveal_item_cooldown") or 0

        levels_raw = treasure_event.get("levels")
        if not levels_raw:
            print("No 'levels' field in data.treasure_event. Keys:", list(treasure_event.keys()))
            return config.TIMERS["TREASURE_EVENT_CHECK_RETRY"]

        levels = json.loads(levels_raw) if isinstance(levels_raw, str) else levels_raw
        if not levels:
            print("Treasure event 'levels' is empty.")
            return config.TIMERS["TREASURE_EVENT_CHECK_RETRY"]

        current_level = max(levels.keys(), key=int)
        level_state = levels[current_level]
        info = level_state.get("info", {})
        cells_info = level_state.get("cells", {})
        if isinstance(cells_info, list):
            cells_info = {str(i): c for i, c in enumerate(cells_info)}

        # Toplanmamış ödülleri hak 0 olsa bile önce topla
        _collect_pending_treasure_rewards(
            current_level, cells_info,
            request_file, body_file, autoLoginUser_file, constants_filepath,
            log_filepath=log_filepath, verbose=verbose
        )

        trophies_found = info.get("found") or 0
        trophies_total = info.get("needed") or 0
        boni_found = info.get("boni_found") or 0
        boni_total = info.get("boni_amount") or 0
        print(f"Level {current_level}: {trophies_found + boni_found}/{trophies_total + boni_total} rewards (tokens: {reveal_items})")

        # Seviye bittiyse bir sonrakini aç (son seviyede çökmeden bekle)
        if (trophies_total + boni_total) > 0 and (trophies_found + boni_found) >= (trophies_total + boni_total):
            next_level_key = str(int(current_level) + 1)
            next_level_info = get_json_value(
                constants_filepath,
                f"event_treasure_locations.standard_balancing.levels.{next_level_key}"
            )
            if not next_level_info:
                print("Final treasure event level completed (or next level missing in constants.json).")
                return time_until_daily_reset()

            create_next_treasure_event_level(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
            return max(next_level_info.get("unlock_duration") or 0, 1)

        # Kilitli seviye beklemesi (int karşılaştırma ile)
        current_level_ts_unlock = info.get("ts_unlock") or 0
        if len(cells_info) == 0 and int(current_level) != 0 and current_level_ts_unlock > current_time:
            wait_time = current_level_ts_unlock - current_time
            print(f"Level {current_level} locked. Waiting {wait_time}s...")
            return wait_time

        # Hak 0 ise ASLA aşağı düşüp open_treasure_cell çağırma
        if reveal_items <= 0:
            wait_time = (ts_reveal_item_collected + treasure_reveal_item_cooldown + 5) - current_time
            if wait_time > 0:
                print(f"No tokens left. Next free claim in {wait_time}s...")
                return wait_time
            print("No tokens left yet (cooldown passed). Retrying in 60s...")
            return config.TIMERS["TREASURE_EVENT_CHECK_RETRY"]

        level_info = get_json_value(
            constants_filepath,
            f"event_treasure_locations.standard_balancing.levels.{current_level}"
        )
        if not level_info:
            print(f"Level info missing in constants.json for level {current_level}. Update constants.json!")
            return config.TIMERS["FALLBACK_TIMER"]

        grid_size = level_info.get("grid_size")
        grid_width = level_info.get("grid_width", grid_size)
        grid_height = level_info.get("grid_height", grid_size)
        if not grid_width or not grid_height:
            print(f"Invalid grid dimensions for level {current_level}: {level_info}")
            return config.TIMERS["FALLBACK_TIMER"]

        player_board = np.full((grid_height, grid_width), UNREVEALED_VALUE, dtype=int)

        for cell_data in cells_info.values():
            x, y = cell_data["x"], cell_data["y"]
            if not (0 <= y < grid_height and 0 <= x < grid_width):
                print(f"Cell out of bounds ({x}, {y}) for grid {grid_width}x{grid_height}!")
                return config.TIMERS["FALLBACK_TIMER"]
            cell_type = cell_data.get("type", 0)
            if cell_type in (1, 2):
                player_board[y][x] = PRIZE_VALUE
            elif "neighbours" in cell_data:
                player_board[y][x] = cell_data["neighbours"]
            else:
                player_board[y][x] = -2  # açılmış ama ipucu sayısı olmayan hücre

        print(f"player_board:\n{player_board}")

        suggested_r, suggested_c, suggested_prob, cell_probabilities = suggest_next_move(
            player_board, trophies_total + boni_total, PRIZE_VALUE, UNREVEALED_VALUE
        )

        if suggested_r is None or suggested_c is None:
            print("No unrevealed cells left to open.")
            return config.TIMERS["TREASURE_EVENT_CHECK_RETRY"]

        print("Calculated Prize Probabilities:")
        display_probabilities_board(cell_probabilities)
        print(f"Next suggested move: ({suggested_c}, {suggested_r}) with probability {suggested_prob*100:.1f}%")

        open_treasure_cell(current_level, suggested_c, suggested_r, False, request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)

        new_treasure_event = get_json_value(autoLoginUser_file, "data.treasure_event") or {}
        levels_new_raw = new_treasure_event.get("levels", "{}")
        levels_new = json.loads(levels_new_raw) if isinstance(levels_new_raw, str) else levels_new_raw
        cells_info_new = levels_new.get(current_level, {}).get("cells", {})
        if isinstance(cells_info_new, list):
            cells_info_new = {str(i): c for i, c in enumerate(cells_info_new)}

        _collect_pending_treasure_rewards(
            current_level, cells_info_new,
            request_file, body_file, autoLoginUser_file, constants_filepath,
            log_filepath=log_filepath, verbose=verbose
        )

        if verbose and cells_info_new:
            for c_data in cells_info_new.values():
                if c_data.get("x") == suggested_c and c_data.get("y") == suggested_r:
                    if c_data.get("type") == 1:
                        print("Hit a trophy!")
                    elif c_data.get("type") == 2:
                        print("Hit a reward!")
                    else:
                        print(f"Hit an empty cell... neighbours: {c_data.get('neighbours')}")
                    break

        print()
        time.sleep(0.5)   
         
    return 10800

def time_until_daily_reset(buffer_minutes=None):
    if buffer_minutes is None:
        buffer_minutes = config.TIMERS["DAILY_RESET_BUFFER_MINUTES"]
    
    now = datetime.datetime.now()
    tomorrow = now.date() + datetime.timedelta(days=1)
    reset_time = datetime.datetime.combine(tomorrow, datetime.datetime.min.time()) + datetime.timedelta(minutes=buffer_minutes)
    return (reset_time - now).total_seconds()

def get_league_opponents(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "getLeagueOpponents",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="League opponents retrieved successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def start_league_fight(character_id, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "startLeagueFight",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "character_id": str(character_id),
            "use_premium": "false",
            "refresh_opponents": "true"
        },
        success_msg="League fight started successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def check_for_league_fight_complete(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "checkForLeagueFightComplete",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="League fight completion checked successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def claim_league_fight_rewards(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "claimLeagueFightRewards",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "discard_item": "false"
        },
        success_msg="League fight rewards claimed successfully",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )

def get_duel_opponents(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "getDuelOpponents",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Duel opponents retrieved successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def start_duel(character_id, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "startDuel",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "character_id": str(character_id),
            "use_premium": "false",
            "refresh_opponents": "true",
            "server_id": "pt13"
        },
        success_msg="Duel started successfully",
        ignore_errors=["errStartDuelAttackCurrentlyNotAllowed"], 
        log_filepath=log_filepath,
        verbose=verbose
    )

def check_for_duel_complete(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "checkForDuelComplete",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Duel completion checked successfully",
        ignore_errors=["errFinishInvalidStatus"], 
        log_filepath=log_filepath,
        verbose=verbose
    )

def claim_duel_rewards(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "claimDuelRewards",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "discard_item": "false",
            "refresh_inventory": "true"
        },
        success_msg="Duel rewards claimed successfully",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )

def start_training(best_training, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="startTraining",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "training_id": str(best_training["id"]),
            "refresh_trainings": "true",
        },
        success_msg="Training started successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def start_training_quest(training_quest, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="startTrainingQuest",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "training_quest_id": str(training_quest["id"]),
            "training_ids": "0",
        },
        success_msg="Training quest started successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def claim_training_quest_rewards(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="claimTrainingQuestRewards",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        success_msg="Training quest rewards claimed successfully",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )

def claim_training_star(request_file, body_file, autoLoginUser_file, discard_item=False, log_filepath=None, verbose=False):
    return perform_request(
        action="claimTrainingStar",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "discard_item": "false",
        },
        success_msg="Training star claimed successfully",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )

def finish_training(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="finishTraining",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        success_msg="Training finished successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def sell_item_request(item_id, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="sellInventoryItem",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "item_id": str(item_id)
        },
        success_msg=f"Sold item {item_id}",
        log_filepath=log_filepath,
        verbose=verbose
    )

def claim_daily_bonus_reward(reward_id, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="claimDailyBonusRewardReward",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "id": str(reward_id),
            "discard_item": "false"
        },
        success_msg=f"Daily bonus reward {reward_id} claimed successfully",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )

def sync_game(request_file, body_file, autoLoginUser_file, force_sync=False, log_filepath=None, verbose=False):
    return perform_request(
        action="syncGame",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "force_sync": "true" if force_sync else "false",
        },
        success_msg="Game synced successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def refresh_training_pool(request_file, body_file, autoLoginUser_file, use_premium=False, use_free=True, log_filepath=None, verbose=False):
    return perform_request(
        action="refreshTrainingPool",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "use_premium": "true" if use_premium else "false",
            "use_free": "true" if use_free else "false",
        },
        success_msg="Training pool refreshed successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def start_world_boss_attack(request_file, body_file, autoLoginUser_file, worldboss_event_id, iterations=1, log_filepath=None, verbose=False):
    return perform_request(
        action="startWorldbossAttack",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "worldboss_event_id": str(worldboss_event_id),
            "iterations": str(iterations),
        },
        success_msg="World boss attack started successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def check_world_boss_attack_complete(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="checkForWorldbossAttackComplete",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        success_msg="World boss attack completion checked",
        log_filepath=log_filepath,
        verbose=verbose
    )

def finish_world_boss_attack(request_file, body_file, autoLoginUser_file, worldboss_event_id, log_filepath=None, verbose=False):
    return perform_request(
        action="finishWorldbossAttack",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "worldboss_event_id": str(worldboss_event_id),
        },
        success_msg="World boss attack finished successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def set_character_stage(stage, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "setCharacterStage",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "stage": str(stage)
        },
        success_msg=f"Character stage set to {stage}",
        log_filepath=log_filepath,
        verbose=verbose
    )

def buy_booster(action, booster_id, duration, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action=str(action),
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "id": str(booster_id),
            "duration": str(duration),
        },
        success_msg=f"Booster {booster_id} purchased successfully",
        log_filepath=log_filepath,
        verbose=verbose
    )

def get_guild_log(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="getGuildLog",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "init_request": "false",
            "rct": "1"
        },
        success_msg="Guild log fetched successfully",
        log_filepath=log_filepath,
        verbose=verbose,
    )

def claim_guild_battle_reward(battle_id, request_file, body_file, autoLoginUser_file, discard_item=False, log_filepath=None, verbose=False):
    return perform_request(
        action="claimGuildBattleReward",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "discard_item": "true" if discard_item else "false",
            "guild_battle_id": str(battle_id),
        },
        success_msg=f"Guild battle rewards claimed successfully (id: {battle_id})",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose,
    )

def claim_guild_dungeon_battle_reward(battle_id, request_file, body_file, autoLoginUser_file, discard_item=False, log_filepath=None, verbose=False):
    return perform_request(
        action="claimGuildDungeonBattleReward",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "discard_item": "true" if discard_item else "false",
            "guild_dungeon_battle_id": str(battle_id),
        },
        success_msg=f"Guild dungeon battle rewards claimed successfully (id: {battle_id})",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose,
    )

def join_guild_battle(attack, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="joinGuildBattle",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        custom_body={
            "attack": "true" if attack else "false"
        },
        success_msg=f"Joined guild battle as {'attacker' if attack else 'defender'}",
        log_filepath=log_filepath,
        verbose=verbose,
    )

def join_guild_dungeon_battle(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        action="joinGuildDungeonBattle",
        request_file=request_file,
        body_file=body_file,
        autoLoginUser_file=autoLoginUser_file,
        success_msg="Guild dungeon battle joined successfully",
        log_filepath=log_filepath,
        verbose=verbose,
    )

def open_treasure_cell(level, x, y, premium, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "openTreasureCell",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "level": str(level),
            "x": str(x),
            "y": str(y),
            "premium": str(premium).lower()
        },
        success_msg=(
            f"Treasure cell opened successfully. "
            f"Level: {level}, X: {x}, Y: {y}, Premium: {premium}"
        ),
        log_filepath=log_filepath,
        verbose=verbose
    )

def collect_treasure_cell_reward(level, x, y, discard_item, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "collectTreasureCellReward",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "level": str(level),
            "x": str(x),
            "y": str(y),
            "discard_item": str(discard_item).lower()
        },
        success_msg=(
            f"Treasure reward collected successfully. "
            f"Level: {level}, X: {x}, Y: {y}, Discard item: {discard_item}"
        ),
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose
    )

def create_next_treasure_event_level(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "createNextTreasureEventLevel",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Next treasure event level created successfully.",
        log_filepath=log_filepath,
        verbose=verbose
    )

def get_json_value(filepath, path=None, default=None):
    with open(filepath, 'r') as f:
        data = json.load(f)
        
    if path is None:
        return data  # return full JSON
    
    # Convert dot-separated string to list of keys
    if isinstance(path, str):
        path = path.split(".")
    
    try:
        return reduce(operator.getitem, path, data)
    except (KeyError, IndexError, TypeError):
        return default

def merge_json(json1, json2, path=None):
    if path is None:
        path = []
        
    # Special case: Append items from data.item to data.items
    if path == ["data"] and isinstance(json2, dict):
        if "item" in json2:
            json2 = json2.copy()
            json2.setdefault("items", [])
            json2["items"].append(json2.pop("item"))
        if "daily_bonus_reward" in json2:
            json2 = json2.copy()
            json2.setdefault("daily_bonus_rewards", [])
            json2["daily_bonus_rewards"].append(json2.pop("daily_bonus_reward"))

    # Special case: If training id changes, wipe out old training data
    elif path == ["data", "training"] and isinstance(json1, dict) and isinstance(json2, dict):
        if json1.get("id") != json2.get("id"):
            return json2  # replace completely
        
    # Special case: items and daily_bonus_rewards → append lists (no duplicates by id)
    elif path in (["data", "items"], ["data", "daily_bonus_rewards"], ["data", "hideout_rooms"]) and isinstance(json1, list) and isinstance(json2, list):
        indexed = {item["id"]: item for item in json1}
    
        for item in json2:
            item_id = item["id"]
            if item_id in indexed:
                # merge existing item
                indexed[item_id] = merge_json(indexed[item_id], item, path + ["id"])
            else:
                indexed[item_id] = item
    
        return list(indexed.values())
    
    # Special case: owned_items → append lists (no duplicates by identifier)
    elif path in (["data", "owned_items"]) and isinstance(json1, list) and isinstance(json2, list):
        indexed = {item["identifier"]: item for item in json1}
    
        for item in json2:
            item_id = item["identifier"]
            if item_id in indexed:
                # merge existing item
                indexed[item_id] = merge_json(indexed[item_id], item, path + ["identifier"])
            else:
                indexed[item_id] = item
    
        return list(indexed.values())

    # If both are dicts → merge recursively
    if isinstance(json1, dict) and isinstance(json2, dict):
        for key, value in json2.items():
            if key in json1:
                json1[key] = merge_json(json1[key], value, path + [key])
            else:
                json1[key] = value
        return json1

    # If both are lists → overwrite
    elif isinstance(json2, list):
        return json2

    # Otherwise → overwrite value
    else:
        return json2

def log_response(action, response, log_file='src/log.txt'):
    timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    try:
        response_json = response.json()
    except ValueError:
        response_json = {
            'non_json_body': response.text[:500]
        }

    log_entry = {
        'timestamp': timestamp,
        'action': action,
        'status_code': response.status_code,
        'response_json': response_json
    }

    with open(log_file, 'a') as log:
        log.write(json.dumps(log_entry) + '\n')
        
def generate_auth(action, user_id):
    # The salt string
    salt = "GN1al351"
    
    # Combine action, salt, and user_id
    combined_string = action + salt + str(user_id)
    
    # Generate the MD5 hash of the combined string
    auth = hashlib.md5(combined_string.encode('utf-8')).hexdigest()
    
    return auth

def parse_request_with_body(request_txt, body_txt):
    # Parsing the request headers (same as before)
    lines = request_txt.strip().splitlines()
    method, path, protocol = lines[0].split(" ")

    headers = {}
    for line in lines[1:]:
        if ": " in line:
            key, value = line.split(": ", 1)
            headers[key] = value

    # Parsing the body (form data) from the body.txt file
    body = {}
    with open(body_txt, 'r') as f:
        body_data = f.read().strip().splitlines()

    for line in body_data:
        if '=' in line:
            key, value = line.split('=', 1)
            body[key] = urllib.parse.unquote(value)  # decode URL-encoded characters if needed

    # Combine everything into a final dictionary
    return {
        "method": method,
        "path": path,
        "protocol": protocol,
        "headers": headers,
        "body": body
    }
        
def perform_request(action, request_file, body_file, autoLoginUser_file, custom_body=None, headers_override=None, success_msg=None, ignore_errors=None, max_attempts=2, log_filepath=None, verbose=False):
    with open(request_file, 'r') as f:
        raw_request = f.read()

    parsed_request = parse_request_with_body(raw_request, body_file)

    # Build the URL
    host = parsed_request["headers"]["Host"]
    path = parsed_request["path"]
    url = f"https://{host}{path}"

    # Get the headers
    headers = parsed_request["headers"].copy()
    if headers_override:
        headers.update(headers_override)

    # Base body
    body = {
        "action": action,
        "user_id": parsed_request["body"]["existing_user_id"],
        "user_session_id": parsed_request["body"]["existing_session_id"],
        "client_version": parsed_request["body"]["client_version"],
        "build_number": parsed_request["body"]["build_number"],
        "auth": generate_auth(action, parsed_request["body"]["existing_user_id"]),
        "rct": "2",
        "keep_active": parsed_request["body"]["keep_active"],
        "device_id": parsed_request["body"]["device_id"],
        "device_type": parsed_request["body"]["device_type"],
    }

    # Merge custom fields
    if custom_body:
        body.update(custom_body)

    encoded_body = urllib.parse.urlencode(body)
    
    # Commented because I've read that requests handles this automatically, so no need to set it up manually
    # headers["Content-Length"] = str(len(encoded_body))
    headers.pop("Content-Length", None)
    headers.pop("Accept-Encoding", None)
    headers.pop("Connection", None)
    
    ignore_errors = set(ignore_errors or [])
    
    for attempt in range(1, max_attempts + 1):
        try:
            response = requests.post(url, headers=headers, data=encoded_body, timeout=30)
        except requests.RequestException as e:
            if attempt < max_attempts:
                print(f"{action} network error (attempt {attempt}/{max_attempts}): {e}. Retrying...")
                time.sleep(3)
                continue
            raise RuntimeError(f"{action} network error: {e}")

        if log_filepath:
            log_response(action, response, log_filepath)

        try:
            response_json = response.json()
        except ValueError:
            if attempt < max_attempts:
                print(f"{action} non-JSON response (status {response.status_code}, attempt {attempt}/{max_attempts}). Retrying...")
                time.sleep(3)
                continue
            raise RuntimeError(f"{action} returned non-JSON response (status {response.status_code}): {response.text[:200]}")

        if response_json.get("error") == "":
            if success_msg and verbose:
                print(success_msg)

            with open(autoLoginUser_file, 'r') as f:
                data = json.load(f)

            with open(autoLoginUser_file, 'w') as f:
                json.dump(merge_json(data, response_json), f, indent=4)

            return response_json
        elif response_json.get("error") == "errUserNotAuthorized":
            if attempt < max_attempts:
                request_user_info(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
                continue
            else:
                break
        elif response_json.get("error") in ignore_errors:
            return response_json
        else:
            raise RuntimeError(f"{action} failed: {response_json.get('error')}")

    raise RuntimeError(f"{action} failed after {max_attempts} attempts")

def request_user_info(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    with open(request_file, 'r') as f:
        raw_request = f.read()

    parsed_request = parse_request_with_body(raw_request, body_file)

    # Build the URL
    host = parsed_request["headers"]["Host"]
    path = parsed_request["path"]
    URL = f"https://{host}{path}"

    # Get the headers
    DEFAULT_HEADERS = parsed_request["headers"]

    # Get the body
    DEFAULT_BODY = parsed_request["body"]
    DEFAULT_BODY["auth"] = generate_auth(DEFAULT_BODY["action"], DEFAULT_BODY["user_id"])

    # Convert the body to x-www-form-urlencoded format
    body = urllib.parse.urlencode(DEFAULT_BODY)

    DEFAULT_HEADERS["Content-Length"] = str(len(body))

    # Send the POST request
    response = requests.post(URL, headers=DEFAULT_HEADERS, data=body)
    
    if log_filepath:
        log_response("autoLoginUser", response, log_filepath)

    # Export the response
    try:
        response_json = response.json()
        if not response_json['error']:
            with open(autoLoginUser_file, "w") as json_file:
                json.dump(response_json, json_file, indent=4)
                print(f"Response saved to {autoLoginUser_file}")
        else:
            raise RuntimeError(f"Response error|request_user_info: {response_json['error']}")
            
    except ValueError:
        with open(autoLoginUser_file + ".txt", "w") as txt_file:
            txt_file.write(response.text)

        raise RuntimeError("Response error|request_user_info: Response is not in JSON format.")

EXPEDITION_SKILL_COST_KEYS = {
    1: "event_expedition_skill_horizontal_energy_cost",
    2: "event_expedition_skill_x_energy_cost",
    3: "event_expedition_skill_vertical_energy_cost",
    4: "event_expedition_skill_circle_energy_cost",
}

_expedition_skill_blocked_states = set()
_expedition_exit_attempted_states = set()
_expedition_skill_min_cost = {2: 45}

def claim_free_expedition_reveal_items(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "claimFreeExpeditionRevealItems",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Free expedition reveal items claimed successfully",
        ignore_errors=[
            "errClaimFreeExpeditionRevealItemsCooldownActive",
            "errClaimFreeTreasureRevealItemsCooldownActive",
        ],
        log_filepath=log_filepath,
        verbose=verbose,
    )


def open_expedition_cell(target_column, target_row, premium, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "openExpeditionCell",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "targetColumn": str(target_column),
            "targetRow": str(target_row),
            "premium": "true" if premium else "false",
        },
        success_msg=f"Expedition cell opened: ({target_column}, {target_row})",
        log_filepath=log_filepath,
        verbose=verbose,
    )


def collect_all_expedition_cell_rewards(collect_exit_cell, discard_item, request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "collectAllExpeditionCellRewards",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "collect_exit_cell": "true" if collect_exit_cell else "false",
            "discard_item": "true" if discard_item else "false",
        },
        success_msg=f"Expedition cell rewards collected (exit={collect_exit_cell})",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose,
    )


def use_expedition_skill(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "useExpeditionSkill",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Expedition skill used successfully",
        ignore_errors=["errUseExpeditionEventSkillNotEnoughEnergy"],
        log_filepath=log_filepath,
        verbose=verbose,
    )


def get_expedition_skill_energy_cost(constants_filepath, skill_id):
    key = EXPEDITION_SKILL_COST_KEYS.get(skill_id)
    if not key:
        return None, None
    val = get_json_value(constants_filepath, key)
    if isinstance(val, (int, float)) and val > 0:
        return int(val), key
    return None, key


def _parse_expedition_cells(cells_raw):
    if not isinstance(cells_raw, dict) or not cells_raw:
        return {}, 0, 0
    board = {}
    max_col = -1
    max_row = -1
    for key, cell in cells_raw.items():
        if not isinstance(cell, dict):
            continue
        try:
            col_str, row_str = str(key).split("_", 1)
            col, row = int(col_str), int(row_str)
        except ValueError:
            continue
        board[(col, row)] = cell
        if col > max_col:
            max_col = col
        if row > max_row:
            max_row = row
    return board, max_col + 1, max_row + 1


def _has_uncollected_expedition_rewards(board):
    return any(
        cell.get("o") and cell.get("t") != 1 and cell.get("r") and not cell.get("rc", False)
        for cell in board.values()
    )


def _find_uncollected_expedition_exit_cell(board):
    for pos, cell in board.items():
        if cell.get("o") and cell.get("t") == 1 and not cell.get("rc", False):
            return pos
    return None


def _count_unopened_neighbors(pos, unopened):
    col, row = pos
    ortho = sum(1 for dc, dr in [(-1, 0), (1, 0), (0, -1), (0, 1)] if (col + dc, row + dr) in unopened)
    diag = sum(1 for dc, dr in [(-1, -1), (-1, 1), (1, -1), (1, 1)] if (col + dc, row + dr) in unopened)
    box2 = sum(
        1
        for dc in range(-2, 3)
        for dr in range(-2, 3)
        if not (dc == 0 and dr == 0) and (col + dc, row + dr) in unopened
    )
    return ortho, diag, box2


def _get_expedition_candidates(board, width, height, current_pos=None):
    opened = {pos for pos, cell in board.items() if cell.get("o")}
    unopened = {pos for pos, cell in board.items() if not cell.get("o")}
    if not unopened:
        return []

    if not opened:
        if current_pos in unopened:
            return [current_pos]
        return [min(unopened, key=lambda p: abs(p[0] - width // 2) + abs(p[1] - height // 2))]

    ortho_dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    return [
        (col, row)
        for (col, row) in unopened
        if any((col + dc, row + dr) in opened for dc, dr in ortho_dirs)
    ]


def _choose_best_expedition_cell(board, frontier, skill_priority=False):
    unopened = {pos for pos, cell in board.items() if not cell.get("o")}

    def score_cell(pos):
        ortho, diag, box2 = _count_unopened_neighbors(pos, unopened)
        if skill_priority:
            return (diag * 4 + ortho * 2 + box2 * 0.5, diag, ortho, box2)
        return (ortho * 3 + diag * 2 + box2 * 0.5, ortho, diag, box2)

    return max(frontier, key=score_cell)


def _load_expedition_state(autoLoginUser_file):
    exp = get_json_value(autoLoginUser_file, "data.expedition_event")
    if not isinstance(exp, dict):
        return None, None, None, None, {}, 0, 0

    data_raw = exp.get("data")
    exp_data = json.loads(data_raw) if isinstance(data_raw, str) else (data_raw or {})
    levels = exp_data.get("l") or []
    if not levels:
        return exp, exp_data, None, None, {}, 0, 0

    level_idx = len(levels) - 1
    level_state = levels[level_idx]
    board, width, height = _parse_expedition_cells(level_state.get("c"))
    return exp, exp_data, level_idx, level_state, board, width, height


def solve_expedition_event(request_file, body_file, autoLoginUser_file, constants_filepath, log_filepath=None, verbose=False):
    retry_timer = config.TIMERS.get("EXPEDITION_EVENT_CHECK_RETRY", 60)
    cooldown = get_json_value(constants_filepath, "event_expedition_free_reveal_item_cooldown") or 0
    auto_use_skill = getattr(config, "use_expedition_skill", True)

    skill_uses = 0
    reward_collect_failures = 0
    auto_collect_exit = getattr(config, "collect_expedition_exit", True)
    exit_collect_failures = 0
    max_iterations = 200

    for _ in range(max_iterations):
        exp, exp_data, level_idx, level_state, board, width, height = _load_expedition_state(autoLoginUser_file)
        if not exp or not exp_data or level_state is None:
            print("[Expedition] data.expedition_event bulunamadı veya eksik.")
            return retry_timer

        current_time = int(time.time())
        ts_collected = exp.get("ts_reveal_item_collected") or 0
        reveal_items = exp.get("event_reveal_items") or 0

        # Yeni seviye henüz açılmamış/kilitli ise
        if not board:
            tsu = level_state.get("tsu") or 0
            if tsu > current_time:
                wait_time = tsu - current_time
                print(f"[Expedition] Level {level_idx + 1} kilitli, {wait_time}s bekleniyor...")
                return wait_time
            print(f"[Expedition] Level {level_idx + 1} hücre haritası boş.")
            return retry_timer

        # Önce açılmış ama toplanmamış ödüller varsa topla (hak 0 olsa bile)
        if _has_uncollected_expedition_rewards(board):
            if reward_collect_failures >= 2:
                print("[Expedition] Ödüller tekrar denemeye rağmen toplanamadı, bekleniyor...")
                return retry_timer
            try:
                claim_with_inventory_retry(
                    collect_all_expedition_cell_rewards,
                    False, False,
                    request_file, body_file, autoLoginUser_file,
                    constants_file=constants_filepath,
                    log_filepath=log_filepath,
                    verbose=verbose,
                )
            except RuntimeError as e:
                print(f"[Expedition] Ödül toplama hatası: {e}")
                return retry_timer

            _, _, _, _, board_after, _, _ = _load_expedition_state(autoLoginUser_file)
            if _has_uncollected_expedition_rewards(board_after):
                reward_collect_failures += 1
                sync_game(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
            else:
                reward_collect_failures = 0
            time.sleep(0.3)
            continue

        # Çıkış hücresi (t=1) açıldıysa topla ve sonraki seviyeye geç
        exit_pos = _find_uncollected_expedition_exit_cell(board)
        if exit_pos is not None and auto_collect_exit:
            exit_key = (exp.get("id"), level_idx)
            if exit_key not in _expedition_exit_attempted_states:
                if verbose:
                    print(f"[Expedition] Çıkış hücresi {exit_pos} toplanıp sonraki seviyeye geçiliyor...")
                try:
                    claim_with_inventory_retry(
                        collect_all_expedition_cell_rewards,
                        True, False,
                        request_file, body_file, autoLoginUser_file,
                        constants_file=constants_filepath,
                        log_filepath=log_filepath,
                        verbose=verbose,
                    )
                except RuntimeError as e:
                    print(f"[Expedition] Çıkış hücresi toplama hatası: {e}")
                    _expedition_exit_attempted_states.add(exit_key)
                    return retry_timer

                time.sleep(0.5)
                _, _, level_idx_after, _, board_after, _, _ = _load_expedition_state(autoLoginUser_file)
                new_idx = level_idx_after if level_idx_after is not None else level_idx
                if (level_idx_after is not None and level_idx_after > level_idx) or _find_uncollected_expedition_exit_cell(board_after) is None:
                    exit_collect_failures = 0
                    if verbose:
                        print(f"[Expedition] Sonraki seviyeye geçildi (Level {new_idx + 1}).")
                    continue

                exit_collect_failures += 1
                if exit_collect_failures >= 2:
                    _expedition_exit_attempted_states.add(exit_key)
                    print("[Expedition] Çıkış hücresi tekrar denemeye rağmen toplanamadı, bu seviye normal devam ediyor...")
                else:
                    sync_game(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
                    continue

        opened = {pos for pos, cell in board.items() if cell.get("o")}
        unopened = {pos for pos, cell in board.items() if not cell.get("o")}

        cc, cr = level_state.get("cc"), level_state.get("cr")
        current_pos = (cc, cr) if isinstance(cc, int) and isinstance(cr, int) else None

        skill_id = exp_data.get("s")
        skill_energy = exp_data.get("se") or 0
        idr = exp_data.get("idr") or 0
        skill_cost, skill_key = get_expedition_skill_energy_cost(constants_filepath, skill_id)

        if skill_cost is not None:
            skill_cost = max(skill_cost, _expedition_skill_min_cost.get(skill_id, 0))

        if verbose:
            print(
                f"[Expedition] Level {level_idx + 1} ({width}x{height}) | "
                f"opened={len(opened)}/{len(board)} | tokens={reveal_items} | "
                f"skill s={skill_id} ({skill_key}) se={skill_energy}/{skill_cost} idr={idr}"
            )

        frontier = _get_expedition_candidates(board, width, height, current_pos)

        # Tahtada açılacak komşu hücre kalmadıysa çıkış hücresini toplamayı dene
        if not frontier:
            exit_key = (exp.get("id"), level_idx, len(opened))
            if exit_key not in _expedition_exit_attempted_states:
                _expedition_exit_attempted_states.add(exit_key)
                try:
                    claim_with_inventory_retry(
                        collect_all_expedition_cell_rewards,
                        True, False,
                        request_file, body_file, autoLoginUser_file,
                        constants_file=constants_filepath,
                        log_filepath=log_filepath,
                        verbose=verbose,
                    )
                    time.sleep(0.5)
                    continue
                except RuntimeError as e:
                    print(f"[Expedition] Çıkış hücresi toplama hatası: {e}")
            print("[Expedition] Açılacak sınır hücre kalmadı.")
            return retry_timer

        skill_ready = (
            auto_use_skill
            and skill_cost is not None
            and skill_energy >= skill_cost
            and skill_uses < 5
        )
        skill_state_key = (skill_id, skill_energy, idr, len(opened), current_pos)

        best_candidate = _choose_best_expedition_cell(board, frontier, skill_priority=skill_ready)

        # x2 / aktif yetenek hazırsa ve konum verimliyse kullan
        if skill_ready and current_pos is not None and skill_state_key not in _expedition_skill_blocked_states:
            cur_ortho, cur_diag, _ = _count_unopened_neighbors(current_pos, unopened)
            _, best_diag, _ = _count_unopened_neighbors(best_candidate, unopened)

            should_use_now = (cur_ortho + cur_diag > 0) and (
                reveal_items <= 0 or cur_diag >= 2 or cur_diag >= best_diag
            )
            if should_use_now:
                try:
                    if verbose:
                        print(f"[Expedition] Yetenek kullanılıyor (s={skill_id}, se={skill_energy}/{skill_cost})...")
                    skill_resp = use_expedition_skill(request_file, body_file, autoLoginUser_file, log_filepath=log_filepath, verbose=verbose)
                    if skill_resp.get("error") == "errUseExpeditionEventSkillNotEnoughEnergy":
                        _expedition_skill_min_cost[skill_id] = skill_energy + 5
                        if verbose:
                            print(f"[Expedition] Yetenek enerjisi yetmedi, sonraki deneme eşiği: {_expedition_skill_min_cost[skill_id]}")
                        continue
                    skill_uses += 1
                    _, exp_data_after, _, _, _, _, _ = _load_expedition_state(autoLoginUser_file)
                    new_se = (exp_data_after or {}).get("se") or 0
                    if new_se >= skill_energy:
                        _expedition_skill_blocked_states.add(skill_state_key)
                    time.sleep(0.5)
                    continue
                except RuntimeError as e:
                    print(f"[Expedition] Yetenek kullanılamadı (bu durum atlanıyor): {e}")
                    _expedition_skill_blocked_states.add(skill_state_key)

        # Hak 0 ise asla openExpeditionCell gönderme
        if reveal_items <= 0:
            wait_time = (ts_collected + cooldown + 5) - current_time
            if cooldown > 0 and wait_time > 0:
                print(f"[Expedition] Hak kalmadı. Sonraki ücretsiz talep {wait_time}s sonra.")
                return wait_time
            print("[Expedition] Hak kalmadı (süre dolmuş olabilir). 60s sonra tekrar denenecek.")
            return retry_timer

        target_col, target_row = best_candidate
        if verbose:
            o_cnt, d_cnt, _ = _count_unopened_neighbors(best_candidate, unopened)
            print(f"[Expedition] Hücre açılıyor: ({target_col}, {target_row}) | komşu boş: ort={o_cnt}, çapraz={d_cnt}")

        try:
            open_expedition_cell(
                target_col, target_row, False,
                request_file, body_file, autoLoginUser_file,
                log_filepath=log_filepath,
                verbose=verbose,
            )
        except RuntimeError as e:
            print(f"[Expedition] Hücre açma hatası ({target_col}, {target_row}): {e}")
            return retry_timer

        exp_new, _, _, _, board_new, _, _ = _load_expedition_state(autoLoginUser_file)
        reveal_new = (exp_new or {}).get("event_reveal_items") or 0
        opened_new = {pos for pos, cell in board_new.items() if cell.get("o")}

        cell_new = board_new.get((target_col, target_row))
        if cell_new:
            ctype = cell_new.get("t")
            if verbose:
                print(f"[Expedition] Sonuç ({target_col}, {target_row}): t={ctype}, r={cell_new.get('r')}")
            if ctype == 1:
                if verbose:
                    print("[Expedition] Çıkış hücresi (expedition_event_token) bulundu!")
            elif ctype not in (0, 2, 3):
                print(f"[Expedition] YENİ HÜCRE TİPİ ({target_col}, {target_row}): {cell_new}")
                print(f"[Expedition] YENİ HÜCRE TİPİ ({target_col}, {target_row}): {cell_new}")

        if reveal_new >= reveal_items and len(opened_new) <= len(opened):
            print("[Expedition] Hücre açma sonrası durum değişmedi, döngü durduruldu.")
            return retry_timer

        time.sleep(0.5)

    return retry_timer

def start_dungeon_quest(dungeon_quest_id, request_file, body_file, autoLoginUser_file, finish_cooldown=False, log_filepath=None, verbose=False):
    return perform_request(
        "startDungeonQuest",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "dungeon_quest_id": str(dungeon_quest_id),
            "finish_cooldown": "true" if finish_cooldown else "false",
        },
        success_msg=f"Dungeon quest {dungeon_quest_id} started successfully",
        log_filepath=log_filepath,
        verbose=verbose,
    )


def finish_dungeon_quest(request_file, body_file, autoLoginUser_file, log_filepath=None, verbose=False):
    return perform_request(
        "finishDungeonQuest",
        request_file,
        body_file,
        autoLoginUser_file,
        success_msg="Dungeon quest finished successfully",
        ignore_errors=["errFinishInvalidStatus"],
        log_filepath=log_filepath,
        verbose=verbose,
    )


def claim_dungeon_quest_rewards(request_file, body_file, autoLoginUser_file, discard_item=False, log_filepath=None, verbose=False):
    return perform_request(
        "claimDungeonQuestRewards",
        request_file,
        body_file,
        autoLoginUser_file,
        custom_body={
            "discard_item": "true" if discard_item else "false",
        },
        success_msg="Dungeon quest rewards claimed successfully",
        ignore_errors=["errInventoryNoEmptySlot"],
        log_filepath=log_filepath,
        verbose=verbose,
    )


def _dungeon_fails_path(autoLoginUser_file):
    import os
    return os.path.join(os.path.dirname(autoLoginUser_file), "dungeon_fails.json")


def _load_dungeon_fails(autoLoginUser_file):
    path = _dungeon_fails_path(autoLoginUser_file)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_dungeon_fails(autoLoginUser_file, fails):
    path = _dungeon_fails_path(autoLoginUser_file)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(fails, f, indent=2)


def get_dungeon_quest_cooldown(constants_filepath):
    val = get_json_value(constants_filepath, "dungeon_quest_cooldown")
    if isinstance(val, (int, float)) and val > 0:
        val = int(val)
        return val * 60 if val <= 120 else val
    return config.TIMERS.get("DUNGEON_FAIL_COOLDOWN", 3600)


def _parse_dungeon_identifier(identifier):
    d_num, q_num = 999, 999
    if isinstance(identifier, str) and "_quest" in identifier:
        left, right = identifier.split("_quest", 1)
        d_digits = "".join(ch for ch in left if ch.isdigit())
        q_digits = "".join(ch for ch in right if ch.isdigit())
        if d_digits:
            d_num = int(d_digits)
        if q_digits:
            q_num = int(q_digits)
    return d_num, q_num


def get_sorted_dungeon_quests(autoLoginUser_file, retry_failed=True, fail_ttl=86400):
    character = get_json_value(autoLoginUser_file, "data.character") or {}
    dungeons = get_json_value(autoLoginUser_file, "data.dungeons") or []
    dungeon_quests = get_json_value(autoLoginUser_file, "data.dungeon_quests") or []

    if not dungeon_quests:
        return []

    my_stats = get_stats(character) if "stat_total_stamina" in character else 0
    my_level = character.get("level") or 0
    now = int(time.time())
    fails = _load_dungeon_fails(autoLoginUser_file)

    active_quest_ids = {
        d.get("current_dungeon_quest_id")
        for d in dungeons
        if isinstance(d, dict) and d.get("status") == 3 and d.get("current_dungeon_quest_id")
    }

    candidates = []
    for q in dungeon_quests:
        if not isinstance(q, dict) or q.get("status") != 1:
            continue
        qid = q.get("id")
        if active_quest_ids and qid not in active_quest_ids:
            continue

        rewards_raw = q.get("rewards", "{}")
        try:
            rewards = json.loads(rewards_raw) if isinstance(rewards_raw, str) else (rewards_raw or {})
        except (ValueError, TypeError):
            rewards = {}

        npc_level = rewards.get("npc_level", 9999)
        if not isinstance(npc_level, (int, float)):
            npc_level = 9999
        hardmode = q.get("hardmode_difficulty") or 0
        mode = q.get("mode") or 0
        d_num, q_num = _parse_dungeon_identifier(q.get("identifier", ""))

        fail_entry = fails.get(str(qid))
        is_failed = False
        fail_ts = 0
        if isinstance(fail_entry, dict):
            fail_ts = fail_entry.get("ts") or 0
            prev_stats = fail_entry.get("stats") or 0
            prev_level = fail_entry.get("level") or 0
            not_stronger = (my_level <= prev_level) and (my_stats < max(prev_stats * 1.03, prev_stats + 100))
            within_ttl = (now - fail_ts) < fail_ttl
            if not_stronger and within_ttl:
                is_failed = True

        if is_failed and not retry_failed:
            continue

        sort_key = (
            (1, fail_ts, npc_level, hardmode, mode, d_num, q_num)
            if is_failed
            else (0, npc_level, hardmode, mode, d_num, q_num, 0)
        )

        entry = q.copy()
        entry["_npc_level"] = npc_level
        entry["_hardmode"] = hardmode
        entry["_mode"] = mode
        entry["_is_failed"] = is_failed
        entry["_sort_key"] = sort_key
        candidates.append(entry)

    candidates.sort(key=lambda item: item["_sort_key"])
    return candidates


def record_dungeon_result(autoLoginUser_file, quest_info, won):
    qid = quest_info.get("id")
    if qid is None:
        return
    fails = _load_dungeon_fails(autoLoginUser_file)
    key = str(qid)

    if won:
        if key in fails:
            fails.pop(key, None)
            _save_dungeon_fails(autoLoginUser_file, fails)
        return

    character = get_json_value(autoLoginUser_file, "data.character") or {}
    my_stats = get_stats(character) if "stat_total_stamina" in character else 0
    my_level = character.get("level") or 0

    fails[key] = {
        "ts": int(time.time()),
        "stats": my_stats,
        "level": my_level,
        "npc_level": quest_info.get("_npc_level"),
        "hardmode": quest_info.get("_hardmode", quest_info.get("hardmode_difficulty", 0)),
        "mode": quest_info.get("_mode", quest_info.get("mode", 0)),
        "identifier": quest_info.get("identifier", ""),
    }
    _save_dungeon_fails(autoLoginUser_file, fails)