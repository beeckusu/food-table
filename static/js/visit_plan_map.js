/*
 * Shared Google Maps helpers for visit plans: script loading, numbered stop
 * markers joined by a route line, and fitting the viewport to a set of points.
 */
window.VisitPlanMap = (function () {
    var STOP_COLOR = '#dc3545';
    var loadingPromise = null;

    function load(apiKey) {
        if (window.google && window.google.maps) return Promise.resolve();
        if (loadingPromise) return loadingPromise;
        loadingPromise = new Promise(function (resolve, reject) {
            window._visitPlanMapsReady = resolve;
            var script = document.createElement('script');
            script.src = 'https://maps.googleapis.com/maps/api/js?key=' + encodeURIComponent(apiKey) +
                '&callback=_visitPlanMapsReady';
            script.async = true;
            script.onerror = reject;
            document.head.appendChild(script);
        });
        return loadingPromise;
    }

    function createMap(el) {
        return new google.maps.Map(el, {
            zoom: 12,
            center: { lat: 43.76, lng: -79.41 },
            mapTypeControl: false,
            streetViewControl: false,
            fullscreenControl: true,
            clickableIcons: false,
        });
    }

    function hasCoords(place) {
        return place.lat !== null && place.lat !== undefined && place.lng !== null && place.lng !== undefined;
    }

    function fitTo(map, places) {
        var located = places.filter(hasCoords);
        if (!located.length) return;
        if (located.length === 1) {
            map.setCenter({ lat: located[0].lat, lng: located[0].lng });
            map.setZoom(15);
            return;
        }
        var bounds = new google.maps.LatLngBounds();
        located.forEach(function (p) { bounds.extend({ lat: p.lat, lng: p.lng }); });
        map.fitBounds(bounds, 48);
    }

    /* Numbered markers for the plan's stops plus a dashed line through them in order. */
    function RouteLayer(map, onStopClick) {
        this.map = map;
        this.onStopClick = onStopClick;
        this.markers = [];
        this.line = new google.maps.Polyline({
            map: map,
            strokeOpacity: 0,
            icons: [{
                icon: { path: 'M 0,-1 0,1', strokeOpacity: 0.9, strokeColor: STOP_COLOR, scale: 3 },
                offset: '0',
                repeat: '14px',
            }],
        });
    }

    RouteLayer.prototype.set = function (stops) {
        var self = this;
        this.markers.forEach(function (m) { m.setMap(null); });
        this.markers = [];
        var path = [];
        stops.forEach(function (stop, i) {
            if (!hasCoords(stop)) { self.markers.push(null); return; }
            var position = { lat: stop.lat, lng: stop.lng };
            path.push(position);
            var marker = new google.maps.Marker({
                position: position,
                map: self.map,
                title: (i + 1) + '. ' + stop.name,
                zIndex: 1000 + i,
                label: { text: String(i + 1), color: '#ffffff', fontSize: '12px', fontWeight: '700' },
                icon: {
                    path: google.maps.SymbolPath.CIRCLE,
                    scale: 13,
                    fillColor: STOP_COLOR,
                    fillOpacity: 1,
                    strokeColor: '#ffffff',
                    strokeWeight: 2,
                },
            });
            if (self.onStopClick) {
                marker.addListener('click', function () { self.onStopClick(i, marker); });
            }
            self.markers.push(marker);
        });
        this.line.setPath(path);
    };

    /* Straight-line distance in km along the located stops, in order. */
    function routeDistanceKm(stops) {
        var located = stops.filter(hasCoords);
        var total = 0;
        for (var i = 1; i < located.length; i++) {
            total += haversineKm(located[i - 1], located[i]);
        }
        return total;
    }

    function haversineKm(a, b) {
        var R = 6371;
        var toRad = Math.PI / 180;
        var dLat = (b.lat - a.lat) * toRad;
        var dLng = (b.lng - a.lng) * toRad;
        var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(a.lat * toRad) * Math.cos(b.lat * toRad) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
        return 2 * R * Math.asin(Math.sqrt(h));
    }

    function formatKm(km) {
        return km < 1 ? Math.round(km * 1000) + ' m' : km.toFixed(1) + ' km';
    }

    return {
        STOP_COLOR: STOP_COLOR,
        load: load,
        createMap: createMap,
        hasCoords: hasCoords,
        fitTo: fitTo,
        RouteLayer: RouteLayer,
        routeDistanceKm: routeDistanceKm,
        haversineKm: haversineKm,
        formatKm: formatKm,
    };
}());
