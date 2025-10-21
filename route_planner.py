from flask import Blueprint, request, jsonify, render_template
import pandas as pd, numpy as np, requests, os, json
from geopy.distance import geodesic
from config import AMAP_KEY

route_planner_bp = Blueprint('route_planner', __name__)

@route_planner_bp.route('/route-planner')
def route_planner_page():
    return render_template('route-planner.html')

@route_planner_bp.route('/api/plan', methods=['POST'])
def plan_route():
    import random
    points = request.json.get('points', [])
    params = request.json.get('params', {})
    route_count = int(params.get('routeCount', 1) or 1)
    max_people = 6000
    base_address = params.get('baseAddress', '')
    valid_points = [p for p in points if p.get('lng') and p.get('lat')]
    def get_base_coord():
        for p in valid_points:
            if base_address and (p.get('address') == base_address or p.get('name') == base_address):
                return float(p['lng']), float(p['lat'])
        if base_address:
            url = f'https://restapi.amap.com/v3/geocode/geo?address={base_address}&key={AMAP_KEY}'
            resp = requests.get(url)
            data = resp.json()
            if data['status'] == '1' and data['geocodes']:
                loc = data['geocodes'][0]['location']
                lng, lat = loc.split(',')
                return float(lng), float(lat)
        return float(valid_points[0]['lng']), float(valid_points[0]['lat'])
    base_lng, base_lat = get_base_coord()
    n = len(valid_points)
    pop_size = 40
    generations = 80
    def random_individual():
        idxs = [i % route_count for i in range(n)]
        random.shuffle(idxs)
        return idxs
    def decode(ind):
        routes = [[] for _ in range(route_count)]
        for i, idx in enumerate(ind):
            routes[idx].append(valid_points[i])
        return routes
    def route_length(route):
        if not route: return 0
        pts = [(base_lat, base_lng)] + [(p['lat'], p['lng']) for p in route] + [(base_lat, base_lng)]
        return sum(geodesic(pts[i], pts[i+1]).km for i in range(len(pts)-1))
    def route_people(route):
        return sum(int(p.get('count', 1)) for p in route)
    def fitness(ind):
        routes = decode(ind)
        lens = [route_length(r) for r in routes]
        peos = [route_people(r) for r in routes]
        max_len = max(lens)
        over_penalty = sum(max(0, p-max_people)*100 for p in peos)
        balance_penalty = np.std(peos)*10
        return max_len + over_penalty + balance_penalty
    def crossover(p1, p2):
        point = random.randint(0, n-1)
        child = p1[:point] + p2[point:]
        return child
    def mutate(ind):
        i = random.randint(0, n-1)
        ind[i] = random.randint(0, route_count-1)
        return ind
    pop = [random_individual() for _ in range(pop_size)]
    for gen in range(generations):
        pop = sorted(pop, key=fitness)
        new_pop = pop[:8]
        while len(new_pop) < pop_size:
            p1, p2 = random.sample(pop[:20], 2)
            child = crossover(p1, p2)
            if random.random() < 0.2:
                child = mutate(child)
            new_pop.append(child)
        pop = new_pop
    best = min(pop, key=fitness)
    best_routes = decode(best)
    result = []
    for i, group in enumerate(best_routes):
        group = sorted(group, key=lambda r: geodesic((r['lat'], r['lng']), (base_lat, base_lng)).km)
        route_points = [{
            'name': '基地',
            'address': base_address,
            'lng': base_lng,
            'lat': base_lat,
            'count': 0,
            'order': 0,
            'route': i+1
        }]
        for j, p in enumerate(group):
            p['order'] = j + 1
            p['route'] = i + 1
            route_points.append(p)
        route_points.append({
            'name': '基地',
            'address': base_address,
            'lng': base_lng,
            'lat': base_lat,
            'count': 0,
            'order': len(route_points),
            'route': i+1
        })
        result.append(route_points)
    return jsonify({'success': True, 'routes': result})

@route_planner_bp.route('/api/recommend_route_count', methods=['POST'])
def recommend_route_count():
    points = request.json.get('points', [])
    coords = np.array([[float(p['lng']), float(p['lat'])] for p in points if p.get('lng') and p.get('lat')])
    if len(coords) < 2:
        return jsonify({'success': False, 'msg': '有效点数过少'})
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    best_score = -1
    best_k = 1
    for k in range(2, min(10, len(coords))):
        kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = kmeans.fit_predict(coords)
        score = silhouette_score(coords, labels)
        if score > best_score:
            best_score = score
            best_k = k
    return jsonify({'success': True, 'recommend_count': best_k})
