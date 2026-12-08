#!/usr/bin/env python3
"""
Полноценный импорт person с TV и модулями
"""
import sys
import os
import re
import json
from html import unescape
from urllib.parse import urlsplit, urlunsplit
from datetime import datetime, timezone
from uuid import uuid4

sys.path.insert(0, '/app/backend')

import asyncio
from pymongo import AsyncMongoClient
from dotenv import load_dotenv

load_dotenv('/app/backend/.env')

MONGO_URL = os.getenv('MONGO_URL')
DB_NAME = os.getenv('DB_NAME')

def parse_date(date_str):
    """Parse Russian date format"""
    if not date_str:
        return None
    
    # Example: "9 февраля 1989 года"
    months = {
        'января': 1, 'февраля': 2, 'марта': 3, 'апреля': 4,
        'мая': 5, 'июня': 6, 'июля': 7, 'августа': 8,
        'сентября': 9, 'октября': 10, 'ноября': 11, 'декабря': 12
    }
    
    match = re.search(r'(\d+)\s+(\w+)\s+(\d{4})', date_str)
    if match:
        day = int(match.group(1))
        month_name = match.group(2)
        year = int(match.group(3))
        month = months.get(month_name, 1)
        return f"{year}-{month:02d}-{day:02d}"
    
    return None

def strip_html(html):
    """Strip HTML tags and clean text"""
    if not html:
        return ""
    # Remove HTML tags
    clean = re.sub(r'<[^>]+>', '', html)
    # Replace &nbsp; and other entities
    clean = clean.replace('&nbsp;', ' ').replace('&mdash;', '—').replace('&ndash;', '–')
    # Remove \r\n and normalize whitespace
    clean = clean.replace('\\r\\n', ' ').replace('\r\n', ' ').replace('\\n', ' ').replace('\n', ' ')
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean

def extract_social_links(tv_data):
    """Extract links using parsed, trusted social-network hostnames."""
    links = {}
    sites = [('vk', 'table-vk', 'vk.com', 'vk.com'),
             ('instagram', 'table-ig', 'instagram.com', 'www.instagram.com'),
             ('youtube', 'table-youtube', 'youtube.com', 'www.youtube.com')]
    for key, field, domain, canonical_host in sites:
        for candidate in re.findall(r"https?://[^\s<>`'\"]+", unescape(tv_data.get(field) or '')):
            try:
                parsed = urlsplit(candidate)
                host = (parsed.hostname or '').lower()
                if (parsed.scheme not in {'http', 'https'} or parsed.username or parsed.password
                        or not (host == domain or host.endswith('.' + domain))
                        or not parsed.path.strip('/')):
                    continue
            except ValueError:
                continue
            path = parsed.path.rstrip('/') if key == 'instagram' else parsed.path
            links[key] = urlunsplit(('https', canonical_host, path, parsed.query, parsed.fragment))
            break
    return links


def create_timeline_modules(tv_data):
    """Create timeline modules from TV data"""
    modules = []
    
    # Find all timeline blocks
    for i in range(1, 10):
        suffix = '' if i == 1 else str(i)
        date_key = f'timeline-block-date{suffix}'
        name_key = f'timeline-block-name{suffix}'
        value_key = f'timeline-block-value{suffix}'
        
        if date_key in tv_data and name_key in tv_data and value_key in tv_data:
            date = tv_data[date_key]
            name = tv_data[name_key]
            value = tv_data[value_key]
            
            # Clean HTML from value
            clean_text = strip_html(value)
            
            modules.append({
                "type": "timeline",
                "data": {
                    "period": date,
                    "title": name,
                    "content": clean_text,
                    "content_html": value
                }
            })
    
    return modules

def convert_to_person(modx_record, tv_data, image_mapping=None):
    """Convert MODX + TV data to MongoDB person"""
    
    # Parse dates
    birth_date = parse_date(tv_data.get('table-value2', ''))
    
    # Extract tags
    tags_str = tv_data.get('tags', '')
    tags = [t.strip() for t in tags_str.split(',') if t.strip()]
    
    # Social links
    social_links = extract_social_links(tv_data)
    
    # Timeline modules
    timeline_modules = create_timeline_modules(tv_data)
    
    # Add bio as text module
    bio_html = modx_record.get('content', '')
    bio_text = strip_html(bio_html)
    
    modules = []
    
    # Add bio module with title if there's content
    if bio_text:
        modules.append({
            "type": "text_block",
            "data": {
                "title": "Биография",
                "content": bio_html,
                "content_text": bio_text
            }
        })
    
    # Add timeline modules
    modules.extend(timeline_modules)
    
    # Parse timestamps
    createdon = int(modx_record.get('createdon', 0) or 0)
    editedon = int(modx_record.get('editedon', 0) or 0)
    
    created_at = datetime.fromtimestamp(createdon, tz=timezone.utc) if createdon > 0 else datetime.now(timezone.utc)
    updated_at = datetime.fromtimestamp(editedon, tz=timezone.utc) if editedon > 0 else created_at
    
    # Cover image with mapping
    cover_image = None
    img_url = tv_data.get('table-image', '') or tv_data.get('img_seo', '')
    if img_url:
        # Check mapping
        if image_mapping and img_url in image_mapping:
            new_url = image_mapping[img_url]
            if new_url:
                cover_image = {
                    "url": new_url,
                    "alt": tv_data.get('table-image-tags', '') or modx_record.get('pagetitle', '')
                }
        
        # Fallback to old URL if no mapping
        if not cover_image:
            cover_image = {
                "url": f"https://humorpedia.ru/{img_url}",
                "alt": tv_data.get('table-image-tags', '') or modx_record.get('pagetitle', '')
            }
    
    person = {
        "_id": str(uuid4()),
        "old_modx_id": int(modx_record['id']),
        "full_name": tv_data.get('table-value', '').strip() or modx_record.get('pagetitle', '').strip(),
        "title": modx_record.get('pagetitle', '').strip(),
        "slug": modx_record.get('alias', '').strip(),
        "description": modx_record.get('description', '').strip(),
        "bio": "",  # Don't duplicate bio in separate field
        "birth_date": birth_date,
        "birth_place": tv_data.get('table-value3', ''),
        "cover_image": cover_image,
        "social_links": social_links,
        "modules": modules,
        "teams": [],
        "shows": [],
        "awards": [],
        "tags": tags,
        "status": "published",  # Set to published!
        "views": 0,
        "created_at": created_at.isoformat(),
        "updated_at": updated_at.isoformat(),
        "seo": {
            "meta_title": modx_record.get('longtitle', '') or modx_record.get('pagetitle', ''),
            "meta_description": modx_record.get('description', ''),
            "keywords": tags
        }
    }
    
    return person

async def import_person_with_tv():
    """Import person with TV data"""
    
    # Load image mapping
    image_mapping = {}
    try:
        with open('/app/migration/image_mapping.json', 'r', encoding='utf-8') as f:
            image_mapping = json.load(f)
        print(f"✅ Загружен image mapping: {len(image_mapping)} записей\n")
    except FileNotFoundError:
        print("⚠️  Image mapping не найден, будут использованы старые URL\n")
    
    # Load ratings
    ratings = {}
    try:
        with open('/app/migration/ratings.json', 'r', encoding='utf-8') as f:
            ratings = json.load(f)
        print(f"✅ Загружен ratings: {len(ratings)} записей\n")
    except FileNotFoundError:
        print("⚠️  Ratings не найдены\n")
    
    # Load raw MODX record
    with open('/app/migration/person_350_raw_line.txt', 'r', encoding='utf-8') as f:
        line = f.read()
    
    # Parse MODX record (using simple split - good enough)
    print("Парсинг MODX record...")
    line = line.strip()
    if line.startswith('('):
        line = line[1:]
    if line.endswith('),'):
        line = line[:-2]
    elif line.endswith(')'):
        line = line[:-1]
    
    # Simple field extraction
    parts = []
    current = ""
    in_quotes = False
    
    for char in line:
        if char == "'" and (not current or current[-1] != '\\'):
            in_quotes = not in_quotes
            if not in_quotes:
                continue
            elif current and current[-1] != ',':
                continue
        
        if char == ',' and not in_quotes:
            parts.append(current)
            current = ""
            continue
        
        current += char
    
    if current:
        parts.append(current)
    
    field_names = [
        'id', 'type', 'contentType', 'pagetitle', 'longtitle', 'description',
        'alias', 'alias_visible', 'link_attributes', 'published', 'pub_date',
        'unpub_date', 'parent', 'isfolder', 'introtext', 'content', 'richtext',
        'template', 'menuindex', 'searchable', 'cacheable', 'createdby',
        'createdon', 'editedby', 'editedon', 'deleted', 'deletedon',
        'deletedby', 'publishedon', 'publishedby', 'menutitle', 'donthit',
        'privateweb', 'privatemgr', 'content_dispo', 'hidemenu', 'class_key',
        'context_key', 'content_type', 'uri', 'uri_override',
        'hide_children_in_tree', 'show_in_tree', 'properties'
    ]
    
    modx_record = {}
    for i, name in enumerate(field_names):
        if i < len(parts):
            modx_record[name] = parts[i]
    
    # Load TV data
    with open('/app/migration/person_350_tv_mapped.json', 'r', encoding='utf-8') as f:
        tv_data = json.load(f)
    
    print("\n" + "="*80)
    print("ПРЕОБРАЗОВАНИЕ В MONGODB")
    print("="*80)
    
    # Convert
    person = convert_to_person(modx_record, tv_data, image_mapping)
    
    # Add rating if exists
    modx_id = str(modx_record['id'])
    if modx_id in ratings:
        rating_data = ratings[modx_id]
        person['rating'] = {
            'average': rating_data['average_rating'],
            'count': rating_data['vote_count']
        }
        print(f"✅ Добавлен рейтинг: {rating_data['average_rating']} ★ ({rating_data['vote_count']} голосов)")
    else:
        person['rating'] = {
            'average': 0,
            'count': 0
        }
    
    print('Запись подготовлена для проверки в файле результата.')
    
    # Save for review
    with open('/app/migration/person_350_final.json', 'w', encoding='utf-8') as f:
        json.dump(person, f, ensure_ascii=False, indent=2)
    
    print("\n✅ Сохранено в person_350_final.json")
    
    # Import to MongoDB
    print("\n" + "="*80)
    print("ИМПОРТ В MONGODB")
    print("="*80)
    
    client = AsyncMongoClient(MONGO_URL)
    db = client[DB_NAME]
    
    # Check if exists
    existing = await db.people.find_one({"old_modx_id": int(modx_record['id'])})
    
    if existing:
        print(f"⚠️  Обновляем существующую запись...")
        person['_id'] = existing['_id']  # Keep existing ID
        await db.people.replace_one({"_id": existing['_id']}, person)
        print(f"✅ ОБНОВЛЕНО!")
        print(f"   ID: {existing['_id']}")
    else:
        result = await db.people.insert_one(person)
        print(f"✅ ИМПОРТИРОВАНО!")
        print(f"   ID: {result.inserted_id}")
    
    print(f"   Модулей: {len(person['modules'])}")
    print(f"   Тегов: {len(person['tags'])}")
    print(f"   Соцсети: {list(person['social_links'].keys())}")
    print(f"   Status: {person['status']}")
    
    await client.close()

if __name__ == "__main__":
    asyncio.run(import_person_with_tv())
