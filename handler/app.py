import json
import uuid
from datetime import datetime
from io import BytesIO
from os import getenv

import boto3
from PIL import Image, ImageOps


s3 = boto3.client("s3")
size = int(getenv('THUMBNAIL_SIZE'))
region_name = str(getenv('REGION_NAME'))
dynamodb_table = str(getenv('DYNAMODB_TABLE'))

dynamodb = boto3.resource('dynamodb', region_name=region_name)


def s3_thumbnail_generator(event, context):
    print("Event::", event)
    bucket = event['Records'][0]['s3']['bucket']['name']
    key = event['Records'][0]['s3']['object']['key']
    img_size = event['Records'][0]['s3']['object']['size']

    if not key.endswith('_thumbnail.png'):
        image = get_s3_image(bucket, key)

        thumbnail = image_to_thumbnail(image)

        thumbnail_key = new_filename(key)

        url = upload_to_s3(bucket, thumbnail_key, thumbnail, img_size)

        return url


def get_s3_image(bucket, key):
    response = s3.get_object(Bucket=bucket, Key=key)
    image_content = response["Body"].read()
    file = BytesIO(image_content)
    img = Image.open(file)
    return img


def image_to_thumbnail(image):
    return ImageOps.fit(image, (size, size), Image.Resampling.LANCZOS)


def new_filename(key):
    key_split = key.rsplit('.', 1)
    return key_split[0] + '_thumbnail.png'


def upload_to_s3(bucket, key, image, img_size):
    out_thumbnail = BytesIO()
    image.save(out_thumbnail, 'PNG')
    out_thumbnail.seek(0)
    response = s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=out_thumbnail,
        ContentType='image/png',
        Metadata={'img-size': str(img_size)}
    )
    print("Response::", response)
    url = '{}/{}/{}'.format(s3.meta.endpoint_url, bucket, key)
    s3_save_thumbnail_url_to_dynamo(url, img_size)
    return url


def s3_save_thumbnail_url_to_dynamo(url, img_size):
    toint = float(img_size*0.53)/1000
    table = dynamodb.Table(dynamodb_table)
    response = table.put_item(
        Item={
            'ImageId': str(uuid.uuid4()),
            'Url': url,
            'ApproxReducedSize': str(toint) + ' KB',
            'CreatedAt': str(datetime.now()),
            'UpdatedAt': str(datetime.now())
        }
    )
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json'
        },
        'body': json.dumps(response)
    }


def s3_get_thumbnail_urls(event, context):
    table = dynamodb.Table(dynamodb_table)
    response = table.scan()
    data = response['Items']
    while 'LastEvaluatedKey' in response:
        response = table.scan(ExclusiveStartKey=response['LastEvaluatedKey'])
        data.extend(response['Items'])
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json'
        },
        'body': json.dumps(data)
    }


def s3_get_thumbnail_item(event, context):
    table = dynamodb.Table(dynamodb_table)
    response = table.get_item(
        Key={
            'ImageId': event['pathParameters']['image_id']
        }
    )
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json'
        },
        'body': json.dumps(response['Item'])
    }


def s3_delete_thumbnail(event, context):
    item_id = event['pathParameters']['image_id']
    table = dynamodb.Table(dynamodb_table)
    response = table.delete_item(
        Key={
            'ImageId': item_id
        }
    )
    if response['ResponseMetadata']['HTTPStatusCode'] == 200:
        json_response = {
            "deleted": True,
            "itemDeleteId": item_id
        }
    else:
        json_response = {
            "statusCode": 500,
            "message": f"An error occurred while deleting the item {item_id}"
        }
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json'
        },
        'body': json.dumps(json_response)
    }
