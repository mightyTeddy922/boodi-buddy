"""실측 캠퍼스 경계와 방문 지점 설정으로 GPS 위치를 분류한다."""

from math import asin, cos, pi, sin, sqrt

from protocol import valid_int

_RADIANS_PER_MICRODEGREE = pi / 180000000
_EARTH_RADIUS_M = 6371000


def _valid_point(point):
    return (isinstance(point, (tuple, list)) and len(point) == 2 and
            valid_int(point[0], -90000000, 90000000) and
            valid_int(point[1], -180000000, 180000000))


def _cross(start, end, point):
    return ((end[0] - start[0]) * (point[1] - start[1]) -
            (end[1] - start[1]) * (point[0] - start[0]))


def _on_edge(start, end, point):
    return (min(start[0], end[0]) <= point[0] <= max(start[0], end[0]) and
            min(start[1], end[1]) <= point[1] <= max(start[1], end[1]) and
            _cross(start, end, point) == 0)


def _intersects(a, b, c, d):
    first, second = _cross(a, b, c), _cross(a, b, d)
    third, fourth = _cross(c, d, a), _cross(c, d, b)
    return (_on_edge(a, b, c) or _on_edge(a, b, d) or _on_edge(c, d, a) or _on_edge(c, d, b) or
            (first and second and third and fourth and
             (first < 0) != (second < 0) and (third < 0) != (fourth < 0)))


def _within_radius(point, center, radius_m):
    lat = point[0] * _RADIANS_PER_MICRODEGREE
    center_lat = center[0] * _RADIANS_PER_MICRODEGREE
    half_lat = (lat - center_lat) * 0.5
    half_lon = (point[1] - center[1]) * _RADIANS_PER_MICRODEGREE * 0.5
    distance = sin(half_lat) ** 2 + cos(lat) * cos(center_lat) * sin(half_lon) ** 2
    return 2 * _EARTH_RADIUS_M * asin(sqrt(min(1, max(0, distance)))) <= radius_m


class Geofence:
    """위도·경도 백만분의 1도 경계와 코드별 방문 중심·반경(m)을 받는다."""

    def __init__(self, boundary, places):
        vertices = tuple(tuple(point) for point in boundary)
        if vertices and vertices[0] == vertices[-1]:
            vertices = vertices[:-1]
        size = len(vertices)
        if size < 3 or any(not _valid_point(point) for point in vertices) or len(set(vertices)) != size:
            raise ValueError("캠퍼스 경계에 서로 다른 유효 꼭짓점이 세 개 이상 필요합니다.")
        longitudes = [point[1] for point in vertices]
        if max(longitudes) - min(longitudes) >= 180000000:
            raise ValueError("캠퍼스 경도 경계는 단일 지역 범위여야 합니다.")
        self._edges = tuple(zip(vertices, vertices[1:] + vertices[:1]))
        if not sum(a[0] * b[1] - a[1] * b[0] for a, b in self._edges):
            raise ValueError("캠퍼스 경계 면적이 0입니다.")
        for index, (a, b) in enumerate(self._edges):
            for next_index in range(index + 2, size):
                if index == 0 and next_index == size - 1:
                    continue
                c, d = self._edges[next_index]
                if _intersects(a, b, c, d):
                    raise ValueError("캠퍼스 경계의 변이 교차합니다.")
        self._places = tuple((code, tuple(center), radius) for code, (center, radius) in places.items())
        for code, center, radius in self._places:
            if (not valid_int(code, 1, 255) or not _valid_point(center) or
                    type(radius) not in (int, float) or not 0 < radius < float("inf") or
                    not self._inside(center)):
                raise ValueError("캠퍼스 내부 방문 코드, 중심점, 반경이 필요합니다.")
        self.place_codes = tuple(code for code, _, _ in self._places)

    def _inside(self, point):
        inside = False
        latitude = point[0]
        for start, end in self._edges:
            if _on_edge(start, end, point):
                return True
            if (start[0] > latitude) != (end[0] > latitude):
                if (_cross(start, end, point) < 0) == (end[0] > start[0]):
                    inside = not inside
        return inside

    def classify(self, position):
        if not _valid_point(position) or not self._inside(position):
            return None
        return tuple(sorted(code for code, center, radius in self._places
                            if _within_radius(position, center, radius)))

    def segment_inside(self, first, second):
        if not self._inside(first) or not self._inside(second):
            return False
        for start, end in self._edges:
            if (_intersects(first, second, start, end) and
                    not (_on_edge(start, end, first) or _on_edge(start, end, second))):
                return False
        return self._inside(((first[0] + second[0]) // 2, (first[1] + second[1]) // 2))
