# data_client.py
import asyncio
import requests
import json
import imaplib
import email
import re
from urllib.parse import urlparse
from urllib.parse import parse_qs
import time
import os
from datetime import datetime

# Email account settings
IMAP_SERVER = "imap.gmail.com"
SMTP_SERVER = "smtp.gmail.com"
EMAIL_ACCOUNT = os.getenv("EMAIL_ACCOUNT")
APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")

GARMIN_TEXT_URL = "https://us0.explore.garmin.com/TextMessage/TxtMsg"

def get_forecast_url(lat, lon):
    basename = "https://api.weather.gov/points"
    rest_url = f"{basename}/{lat},{lon}" 
    response = requests.get(rest_url)
    if response.status_code == 200:
        jData = json.loads(response.content)
        properties = jData['properties']
        gridId = properties['gridId']
        gridX = properties['gridX']
        gridY = properties['gridY']
        forecast = properties['forecast']
        forecast_hourly = properties['forecastHourly']
        return forecast
    else:
        print(f"Error: {response.status_code} - {response.text}")
        return None

def get_forecast(url, tags):
    forecast_texts = []
    response = requests.get(url)
    if response.status_code == 200:
        jData = json.loads(response.content)
        properties = jData['properties']
        elevation = get_elevation_ft(properties)
        number_forecasts_to_send = get_number_of_forecasts_to_send(tags)
        periods = properties['periods']
        for period in periods:
            forecast_number = period['number']
            if forecast_number > number_forecasts_to_send:
                break
            name = period['name']
            startTime = period['startTime']
            endTime = period['endTime']
            temperature_text = get_temperature_text(period, tags)
            probability_of_precip = get_probability_of_precip(period, tags)
            wind_text = get_wind_text(period, tags)
            forecast_text = get_detailed_forecast(period, tags)
            text = f"{elevation}' {name}:{temperature_text} {probability_of_precip} {wind_text} {forecast_text}"
            text = ' '.join(text.split())
            split_forecast = split_forecast_to_160ch(text)
            forecast_texts += split_forecast
    else:
        print(f"Error: {response.status_code} - {response.text}")
    return forecast_texts

def get_detailed_forecast(period, tags):
    if 'detailed' in tags or 'detail' in tags:
        return period['detailedForecast']
    return period['shortForecast']

def get_temperature_text(period, tags):
    if 'temp' in tags or 'temperature' in tags:
        is_daytime = period['isDaytime']
        temperature = str(period['temperature'])
        temperature_unit = period['temperatureUnit']
        return f"{'HI' if is_daytime else 'LO'} {temperature}{temperature_unit}."
    return ''

def get_wind_text(period, tags):
    if 'wind' in tags:
        wind_speed = period['windSpeed']
        wind_direction = period['windDirection']
        return f"Wind {wind_direction} {wind_speed}."
    return ''

def get_elevation_ft(properties):
    elevation_obj = properties['elevation']
    elevation = elevation_obj['value']
    unit_code = elevation_obj['unitCode']
    if unit_code == 'wmoUnit:m':
        elevation = elevation * 3.28084
    return round(elevation)

def get_probability_of_precip(period, tags):
    if 'precip' in tags or 'precipitation' in tags or 'ppt' in tags:
        probability_of_precip_obj = period['probabilityOfPrecipitation']
        probability_of_precip = str(probability_of_precip_obj['value'])
        unit_code = probability_of_precip_obj['unitCode']
        if unit_code == 'wmoUnit:percent':
            probability_of_precip += '%'
        return f"{probability_of_precip} precip."
    return ''

def get_number_of_forecasts_to_send(tags):
    for tag in tags:
        if tag.endswith('day'):
            tag2 = tag.replace('day', '')
            if int(tag2) != 0:
                return 2 * int(tag2)
    return 8

def split_forecast_to_160ch(forecast):
    chunk_length = 155 # because we need to account for, e.g., '1/3:'
    intermediate = [forecast[i:i + chunk_length] for i in range(0, len(forecast), chunk_length)]
    return [f"{f"{i+1}/{len(intermediate)}:" if len(intermediate) > 1 else ''}{intermediate[i]}" for i in range(len(intermediate))]

def extract_tags(email_body):
    first_line = email_body.split('\n', 1)[0].strip()
    return re.split(',| |;', first_line)

def extract_message_id(email_body):
    for line in email_body.split('\n'):
        if 'explore.garmin.com' in line:
            parsed_url = urlparse(line.strip())
            message_id = parse_qs(parsed_url.query)['extId'][0]
            reply_address = parse_qs(parsed_url.query)['adr'][0]
            return message_id, reply_address
    return None

async def receive():
    tags = ['weather', 'wind', 'precip', '2 day']
    lat = "48.028375"
    lon = "-120.950224"
    url = await get_forecast_url(lat, lon)
    if url is None: return
    forecast_texts = await get_forecast(url, tags)
    print(forecast_texts)

def check_inbox_and_reply():
    # Connect to IMAP
    mail = imaplib.IMAP4_SSL(IMAP_SERVER)
    mail.login(EMAIL_ACCOUNT, APP_PASSWORD)
    mail.select("inbox")

    # Search unread messages
    status, data = mail.search(None, 'UNSEEN')
    print(f"Found {len(data[0].split())} messages.")
    for num in data[0].split():
        status, msg_data = mail.fetch(num, '(RFC822)')
        msg = email.message_from_bytes(msg_data[0][1])

        sender = email.utils.parseaddr(msg["From"])[1]
        body = ""

        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body = part.get_payload(decode=True).decode()
        else:
            body = msg.get_payload(decode=True).decode()

        if 'inReach' not in body:
            continue
        
        tags = extract_tags(body)
        message_id, reply_address = extract_message_id(body)

        # Look for lat/lon in the email body
        match = re.search(r"Lat\s([-+]?\d{1,3}\.\d+)\s*Lon\s*([-+]?\d{1,3}\.\d+)", body)
        if message_id and match:
            lat, lon = match.groups()
            forecast_url = get_forecast_url(lat, lon)
            if forecast_url is None:
                continue

            print(f"Found a message to process with message_id {message_id}, tags {tags}, lat/lon {lat},{lon}")

            forecast_texts = get_forecast(forecast_url, tags)
            print(forecast_texts)

            post_forecasts_to_inreach(forecast_texts, message_id, reply_address)
            print(f"Replied to {sender} with forecast.")

    mail.logout()


def post_forecasts_to_inreach(forecast_texts, message_id, reply_address):
    for i, forecast_text in enumerate(forecast_texts):
        payload = {'ReplyAddress': reply_address, 'ReplyMessage': forecast_text, 'Guid': message_id, 'MessageId': '451797250'}
        response = requests.post(GARMIN_TEXT_URL, data=payload)
        if response.status_code == 200:
            print('Posted forecast ' + str(i))
        else:
            print(f"Error: {response.status_code} - {response.text}")
        time.sleep(5)

if __name__ == "__main__":
    check_inbox_and_reply()


#asyncio.run(receive())
