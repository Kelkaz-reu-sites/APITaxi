"""Integration between REZO and the actual geographic index."""
import time
from unittest import mock

from APITaxi2 import tasks, redis_backend
from APITaxi_models2 import Hail
from APITaxi_models2.unittest.factories import HailFactory, TaxiFactory


def test_only_the_active_device_renews_a_real_fix(app, operateur, moteur):
    taxi = TaxiFactory(added_by=operateur.user, vehicle__descriptions__status="off")
    def push(device, claim=False, age=0):
        return operateur.client.post('/geotaxi/', headers={
            'X-Rezo-Driver-Device': device, 'X-Rezo-Claim-Gps': '1' if claim else '0',
        }, json={'data': [{'positions': [{
            'taxi_id': taxi.id, 'lon': 2.46, 'lat': 48.86,
            'measured_at_ms': int(time.time() * 1000) - age,
        }]}]})
    assert push('A', True, 210000).status_code == 409
    assert push('A', True, 8000).status_code == 200
    assert redis_backend.get_taxi(taxi.id, operateur.user.email).timestamp <= time.time() - 7
    assert push('B').status_code == 409
    url = '/taxis/' + taxi.id
    headers = {'X-Rezo-Driver-Device': 'A'}
    assert operateur.client.put(url, headers=headers, json={'data': [{'status': 'free'}]}).status_code == 200
    assert operateur.client.get(url, headers=headers).json['data'][0]['owns_position'] is True
    assert operateur.client.post(url + '/suspend', json={}, headers={'X-Rezo-Driver-Device': 'B'}).json['data'][0]['status'] == 'free'
    assert push('B', True).status_code == 200
    assert push('A').status_code == 409
    hail = HailFactory(added_by=moteur.user, operateur=operateur.user, taxi=taxi,
                       customer_lat=48.86, customer_lon=2.35, status='customer_on_board')
    assert push('B').status_code == 409
    assert push('A', True).status_code == 409
    detail = moteur.client.get('/hails/' + hail.id).json['data'][0]['taxi']
    assert detail['position']['lat'] is None
    assert 7800 < detail['crowfly_distance'] < 8300


def test_reserved_hail_reference_survives_lost_response(app, operateur, moteur):
    app.config['FAKE_TAXI_ID'] = False
    taxi = TaxiFactory(added_by=operateur.user, vehicle__descriptions__status='free')
    app.redis.hset('taxi:' + taxi.id, operateur.user.email, '%s 48.84 2.35 free phone 2' % int(time.time()))
    ref = 'rz_' + 'a' * 32
    body = {'data': [{'customer_address': 'Test', 'customer_id': 'customer_race',
                      'customer_lon': 2.3098, 'customer_lat': 48.851,
                      'customer_phone_number': '+336868686', 'taxi_id': taxi.id,
                      'operateur': operateur.user.email}]}
    def send():
        return moteur.client.post('/hails/', json=body, headers={'X-Rezo-Hail-Id': ref})
    with mock.patch.object(tasks.send_request_operator, 'apply_async') as dispatch:
        assert send().json['data'][0]['id'] == ref
        assert send().json['data'][0]['id'] == ref
        body['data'][0]['customer_id'] = 'another'
        assert send().status_code == 409
        assert Hail.query.count() == 1
        dispatch.assert_called_once()
