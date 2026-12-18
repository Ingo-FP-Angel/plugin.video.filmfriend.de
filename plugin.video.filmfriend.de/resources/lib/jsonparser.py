# -*- coding: utf-8 -*-
import base64
import json
import time
import urllib.parse

import requests
import xbmcaddon
import xbmcgui

import resources.lib.external.libmediathek4utils as lm4utils

__addon__ = xbmcaddon.Addon()
__addonid__ = __addon__.getAddonInfo('id')
__addonname__ = __addon__.getAddonInfo('name')

base = 'https://api.vod.filmwerte.de/api/v1/'

german = {
	'order':'GermanName',

	'synopsis':'germanSynopsis',
	'title':'germanTitle',
	'name':'germanName',
	'teaser':'germanTeaser',
}

english = {
	'order':'EnglishName',

	'synopsis':'englishSynopsis',
	'title':'englishTitle',
	'name':'englishName',
	'teaser':'englishTeaser',
}

french = {
	'order':'FrenchName',

	'synopsis':'frenchSynopsis',
	'title':'frenchTitle',
	'name':'frenchName',
	'teaser':'frenchTeaser',
}

italian = {
	'order':'ItalianName',

	'synopsis':'italianSynopsis',
	'title':'italianTitle',
	'name':'italianName',
	'teaser':'italianTeaser',
}

languages = {
	'en':english,
	'de':german,
	'fr':french,
	'it':italian,
}

langCode = lm4utils.getSetting('language')
if langCode in ['system', '']:
	l = lm4utils.getISO6391()
	if l in languages:
		langCode = l
	else:
		langCode = 'en'

lang = languages[langCode]

def fetchJson(url,headers=None):
	if headers is None:
		headers = {
			'Accept-Language': langCode
		}
	else:
		headers.update({
			'Accept-Language': langCode
		})

	response = requests.get(url,headers=headers)
	if response.status_code > 299:
		lm4utils.log(f'[{__addonid__}] fetchJson {url} -> {response.status_code}: {response.text[:500]}')
	if response.status_code == 401:
		xbmcgui.Dialog().ok(__addonname__, lm4utils.getTranslation(30509))
		return
	if response.status_code > 299:
		raise RuntimeError(f"Fetching '{url}' failed with code '{response.status_code}' and optional message '{response.text}'")

	return response.json()

def parseMain():
	j = requests.get(f'{base}tenant-groups/21960588-0518-4dd3-89e5-f25ba5bf5631/navigation').json()

def parseGenres():
	tenant = lm4utils.getSetting("tenant")
	if tenant == '':
		lm4utils.displayMsg(lm4utils.getTranslation(30512), lm4utils.getTranslation(30513))
		return [], []

	# get list of genres
	genres = fetchJson(f'https://api.tenant.frontend.vod.filmwerte.de/v11/{tenant}/genres')
	genre_names = [d["name"] for d in genres]
	genre_ids = [d["id"] for d in genres]
	return genre_names, genre_ids

def parseWatchList(params,content='videos'):
	_checkTokenExpired()
	token = lm4utils.getTokenWithErrorNotification()
	if token is None or token == '':
		return _emptyPage(content)

	headers = {
		'Authorization':f'Bearer {token}'
	}

	j = fetchJson(f'https://api.tenant.frontend.vod.filmwerte.de/v11/{lm4utils.getSetting("tenant")}/watchlist{params}',headers)
	return parseResponse(j,content)

# library list / tenant group per country (same ids as in login.py)
_countryTenantGroups = {
	'at': '8bd3757f-bb3f-4ffe-9543-3424497ef47d',
	'be': '4a77619f-0d4a-48ad-bf45-5bb606d78be3',
	'de': 'fba2f8b5-6a3a-4da3-b555-21613a88d3ef',
	'ch': 'b9b657d4-48c4-4827-a257-d1b0b44a278a',
	'fr': '8737e70b-fc96-4512-900d-5983294a41dc',
	'li': '98c45053-c03a-4a40-9840-a97441ad3413',
	'lu': '84976d73-3277-452f-9d82-c89967118f7f',
}

def _toV20Params(params):
	# old tenant-group search used kinds=Video&videoKinds=Movie, v20 uses kinds=Movie directly
	q = urllib.parse.parse_qsl(params.lstrip('?'), keep_blank_values=False)
	videoKinds = [v for k, v in q if k == 'videoKinds']
	out = []
	for k, v in q:
		if k in ('facets', 'videoKinds'):
			continue
		if k == 'kinds' and v == 'Video':
			if any(kk in ('season', 'seasonId') for kk, _ in q):
				out.append(('kinds', 'Episode'))
			else:
				for vk in (videoKinds or ['Movie']):
					out.append(('kinds', vk))
			continue
		if k == 'orderBy' and v in ('MonthlyImpressionScore',):
			# not accepted by v20 anymore -> let the server use its default order
			continue
		if k == 'orderBy' and v in ('GermanName', 'EnglishName', 'FrenchName', 'ItalianName', 'GermanOrder', 'EnglishOrder', 'FrenchOrder', 'ItalianOrder'):
			v = 'Title'
		# v20 filter names (the website uses categoryIds=...; old API used categories=...)
		k = {'series': 'seriesId', 'season': 'seasonId', 'categories': 'categoryIds', 'genres': 'genreIds'}.get(k, k)
		out.append((k, v))
	return '?' + urllib.parse.urlencode(out)

def _getV20(url, headers):
	h = {'Accept-Language': langCode}
	if headers:
		h.update(headers)
	for attempt in range(2):
		lm4utils.log(f'[{__addonid__}] search GET: {url}')
		response = requests.get(url, headers=h)
		if response.status_code == 400 and attempt == 0 and 'orderBy' in response.text:
			# v20 rejects some old sort orders (e.g. GermanName) -> retry without sorting
			lm4utils.log(f'[{__addonid__}] orderBy rejected, retrying without: {response.text[:300]}')
			parsed = urllib.parse.urlparse(url)
			q = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query) if k not in ('orderBy', 'sortDirection')]
			url = parsed._replace(query=urllib.parse.urlencode(q)).geturl()
			continue
		break
	if response.status_code == 401:
		xbmcgui.Dialog().ok(__addonname__, lm4utils.getTranslation(30509))
		return None
	if response.status_code > 299:
		lm4utils.log(f'[{__addonid__}] search failed {response.status_code}: {response.text[:500]}')
		xbmcgui.Dialog().notification(__addonname__, f'HTTP {response.status_code}', xbmcgui.NOTIFICATION_ERROR)
		return None
	return response.json()

def _filterByParent(j, params):
	# safety net: if the server ignores the series/season filter, drop results that belong elsewhere
	if not j or 'results' not in j:
		return j
	q = dict(urllib.parse.parse_qsl(params.lstrip('?')))
	wanted = None
	if q.get('series'):
		wanted = ('series', q['series'])
	elif q.get('season'):
		wanted = ('season', q['season'])
	if wanted is None:
		return j
	parentKey, parentId = wanted
	kept = []
	for item in j['results']:
		result = item.get('result') or item.get(str(item.get('kind', '')).lower()) or {}
		parent = result.get(parentKey) or {}
		if parent.get('id') == parentId:
			kept.append(item)
	lm4utils.log(f'[{__addonid__}] filter {parentKey}={parentId}: kept {len(kept)} of {len(j["results"])} results')
	j['results'] = kept
	return j

def parseSearch(params,content='videos'):
	tenant = lm4utils.getSetting('tenant')
	if tenant == '':
		lm4utils.displayMsg(lm4utils.getTranslation(30512), lm4utils.getTranslation(30513))
		return _emptyPage(content)

	_checkTokenExpired()
	token = lm4utils.getSetting('access_token')
	headers = {'Authorization': f'Bearer {token}'} if token else None

	q = dict(urllib.parse.parse_qsl(params.lstrip('?')))
	apiV20 = f'https://api.tenant.frontend.vod.filmwerte.de/v20/{tenant}'
	if q.get('kinds') == 'Season' and q.get('series'):
		# v20: seasons of a series come from their own endpoint (plain list)
		seasons = _getV20(f"{apiV20}/series/{q['series']}/seasons", headers) or []
		seriesInfo = {'id': q['series'], 'title': q.get('seriesTitle', '')}
		for season in seasons:
			if not season.get('series'):
				season['series'] = seriesInfo
		j = {'results': [{'kind': 'Season', 'season': x} for x in seasons]}
	elif q.get('season'):
		# v20: episodes of a season (plain list)
		episodes = _getV20(f"{apiV20}/seasons/{q['season']}/episodes", headers) or []
		for ep in episodes:
			ep['_seasonNumber'] = q.get('seasonNumber')
		j = {'results': [{'kind': 'Episode', 'episode': x} for x in episodes]}
	else:
		url = f'{apiV20}/search{_toV20Params(params)}'
		j = _getV20(url, headers)
	try:
		lm4utils.log(f'[{__addonid__}] search response (first 3000 chars): {json.dumps(j)[:3000]}')
	except Exception:
		pass
	return parseResponse(j,content)

def parseResponse(responseJson, content='videos'):
	res = _emptyPage(content)
	if responseJson is None or 'results' not in responseJson:
		return res

	for item in responseJson['results']:
		if 'result' in item:
			result = item['result']
		else:
			result = item[item['kind'].lower()]
		if item['kind'] == 'Series':
			d = {'type':'tvshow', 'params':{'mode':'listSearch', 'content':'tvshows'}, 'metadata':{'art':{}}}
			d['metadata']['name'] = _getString(result,'title')
			d['metadata']['plot'] = _getString(result,'synopsis')
			d['metadata']['art'] = _getArt(result)

			d['params']['params'] = f'?kinds=Season&series={result["id"]}&seriesTitle={urllib.parse.quote(d["metadata"]["name"] or "")}'
			res['items'].append(d)


		elif item['kind'] == 'Season':
			d = {'type':'season', 'params':{'mode':'listSearch', 'content':'episodes'}, 'metadata':{'art':{},'genres':[]}}
			seriesInfo = result.get('series') or {}
			seriesName = _getString(seriesInfo,'title')
			d['metadata']['name'] = f"{seriesName} - Staffel {str(result['seasonNumber'])}" if seriesName else f"Staffel {str(result['seasonNumber'])}"
			d['metadata']['plot'] = _getString(result,'synopsis')

			d['metadata']['season'] = result['seasonNumber']
			d['metadata']['mpaa'] = _plain(result.get('motionPictureContentRating'))
			d['metadata']['art'] = _getArt(result)
			if seriesInfo.get('genres'):
				for genre in seriesInfo['genres']:
					d['metadata']['genres'].append(_getString(genre,'name'))
			if result.get('releaseDate'):
				d['metadata']['year'] = result['releaseDate'][:4]
				d['metadata']['premiered'] = result['releaseDate'][:10]
				d['metadata']['aired'] = result['releaseDate'][:10]

			d['params']['params'] = f'?kinds=Video&season={result["id"]}&seasonNumber={result["seasonNumber"]}'
			res['items'].append(d)


		elif item['kind'] in ('Video', 'Movie', 'Episode'):
			d = {'type':'movie', 'params':{'mode':'playVideo'}, 'metadata':{'art':{},'actors':[],'directors':[],'artists':[],'writers':[],'genres':[],'credits':[]}}
			d['metadata']['name'] = _getString(result,'title')
			if result.get('originalTitle'):
				d['metadata']['originaltitle'] = _plain(result['originalTitle'])
			d['metadata']['plot'] = _getString(result,'synopsis')
			d['metadata']['plotoutline'] = _getString(result,'teaser')

			if result.get('season'):
				d['metadata']['season'] = result['season']['seasonNumber']
			elif result.get('_seasonNumber'):
				d['metadata']['season'] = int(result['_seasonNumber'])
			if result.get('episodeNumber') is not None:
				d['metadata']['episode'] = result['episodeNumber']
				d['metadata']['name'] = f"{result['episodeNumber']}. {d['metadata']['name']}"
				d['type'] = 'episode'
			d['metadata']['duration'] = result.get('runtime') or 0
			if result.get('releaseDate'):
				d['metadata']['year'] = result['releaseDate'][:4]
				d['metadata']['premiered'] = result['releaseDate'][:10]
				d['metadata']['aired'] = result['releaseDate'][:10]
			d['metadata']['art'] = _getArt(result)

			if result.get('participations'):
				for participant in result['participations']:
					if participant['kind'] in ['Actor', 'Voice']:
						d['metadata']['actors'].append({'role':participant.get('englishDescription',''),'name':_getName(participant)})
					elif participant['kind'] in ['Director', 'Producer']:
						d['metadata']['directors'].append(_getName(participant))
					elif participant['kind'] == 'Composer':
						d['metadata']['artists'].append(_getName(participant))
					elif participant['kind'] in ['Writer', 'Editor']:
						d['metadata']['writers'].append(_getName(participant))
					elif participant['kind'] in ['Misc', 'Camera']:
						d['metadata']['credits'].append(_getName(participant))
			if result.get('genres'):
				for genre in result['genres']:
					d['metadata']['genres'].append(_getString(genre,'name'))

			d['params']['video'] = result["id"]
			res['items'].append(d)

		else:
			lm4utils.log(f'[{__addonid__}] Unsupported kind of media: {item["kind"]}')

	if content == 'tvshows':
		# sort by name unless we're showing the seasons of a single tv show, then sort by season number
		res['items'] = sorted(res['items'], key=lambda entry: entry['metadata']['season'] if entry['type'] == 'season' else entry['metadata']['name'])
	elif content == 'episodes':
		res['items'] = sorted(res['items'], key=lambda entry: entry['metadata']['episode'])

	return res

def getVideoUrl(videoId):
	_checkTokenExpired()
	token = lm4utils.getTokenWithErrorNotification()
	if token is None or token == '':
		return _emptyMedia()

	headers = {
		'Authorization':f'Bearer {lm4utils.getSetting("access_token")}'
	}

	# first check the media type and if it's currently available
	mediaType = "movies"
	hasDetails = False
	available = False
	response = requests.get(f'https://api.tenant.frontend.vod.filmwerte.de/v11/{lm4utils.getSetting("tenant")}/{mediaType}/{videoId}',headers=headers)
	if response.status_code == 200:
		hasDetails = True
		available = response.json()["state"]["kind"] == "Active"
		response = requests.get(f'https://api.tenant.frontend.vod.filmwerte.de/v11/{lm4utils.getSetting("tenant")}/{mediaType}/{videoId}/uri',headers=headers)
	elif response.status_code == 404:
		# fallback: try if it's an episode
		mediaType = "episodes"
		response = requests.get(f'https://api.tenant.frontend.vod.filmwerte.de/v11/{lm4utils.getSetting("tenant")}/{mediaType}/{videoId}',headers=headers)
		if response.status_code == 200:
			hasDetails = True
			available = response.json()["state"]["kind"] == "Active"
			response = requests.get(f'https://api.tenant.frontend.vod.filmwerte.de/v11/{lm4utils.getSetting("tenant")}/{mediaType}/{videoId}/uri',headers=headers)
		else:
			lm4utils.log(f"[{__addonid__}] Unexpected status code when getting media details with fallback: {response.status_code}.")
	else:
		lm4utils.log(f"[{__addonid__}] Unexpected status code when getting media details: {response.status_code}.")

	if hasDetails and not available:
		lm4utils.displayMsg(lm4utils.getTranslation(30603), lm4utils.getTranslation(30604))
		return _emptyMedia()

	videoInfo = response.json()
	url = f'{videoInfo["mpegDash"]}'
	wvheaders = '&content-type='
	licenseserverurl = f'{videoInfo["widevineLicenseServerUri"]}|{wvheaders}|R{{SSM}}|'
	return {'media':[{'url':url, 'licenseserverurl':licenseserverurl, 'type': 'video', 'stream':'DASH'}]}

def _emptyPage(content='videos'):
	return {'items': [], 'content': content, 'pagination': {'currentPage': 0}}

def _emptyMedia():
	return {'media':[]}

def _checkTokenExpired():
	tokenString = lm4utils.getSetting("access_token")
	if tokenString is None or tokenString == '':
		lm4utils.log(f"[{__addonid__}] Access token missing, cannot check token expiration. Need to login first?")
		return

	isExpired = False
	try:
		# not using "pyjwt" as it uses "cryptography" and some versions of that module make the addon fail to load
		# with "PyO3 modules may only be initialized once per interpreter process"
		# so yes, were not properly validating the token, just getting the expiration value
		payload = tokenString.split(".")[1]
		payloadWithPadding = f"{payload}{'=' * (4 - len(payload) % 4)}"
		tokenBody = json.loads(base64.b64decode(payloadWithPadding))
		expiry = tokenBody['exp']
		lm4utils.log(f'[{__addonid__}] Access token expires at: {time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(expiry))}')
		if expiry <= time.time():
			isExpired = True
	except Exception as e:
		lm4utils.log(f'[{__addonid__}] Access token parsing failed: {e}')
		isExpired = True
	
	if isExpired:
		lm4utils.log(f"[{__addonid__}] Access token expired. Will fetch new token.")
		_getNewToken()

def _getNewToken():
	refresh_token = lm4utils.getSetting('refresh_token')
	if refresh_token is None or refresh_token == '':
		lm4utils.log(f"[{__addonid__}] Cannot fetch new access token. Refresh token is missing.")
		return

	# saving the provider in the addon settings was introduced in v1.0.9
	# if last login was done in an earlier version the provider will be empty
	# in this case the user will have to manually login again
	# this check can be removed in a later version
	provider = lm4utils.getSetting("provider")
	if provider is None or provider == '':
		lm4utils.log(f"[{__addonid__}] Cannot fetch new access token. Provider value is missing.")
		return

	# saving the provider_type in the addon settings was introduced in v1.1.0
	# if last login was done in an earlier version the provider_type will be empty
	# in this case the user will have to manually login again
	# this check can be removed in a later version
	providerType = lm4utils.getSetting("provider_type")

	if providerType is None or providerType == '':
		lm4utils.log(f"[{__addonid__}] Cannot fetch new access token. Provider type value is missing.")
		return

	tokenUrl = 'https://api.tenant.frontend.vod.filmwerte.de/connect/token'
	formdata = {
		'client_id': f'filmwerte-vod-frontend',
		'provider': provider,
		'refresh_token': refresh_token,
		'grant_type': 'refresh_token',
		'scope': 'offline_access'
	}
	headers = {
		"Content-Type": 'application/x-www-form-urlencoded',
	}
	lm4utils.log(f'[{__addonid__}] token refresh POST: {tokenUrl}')
	lm4utils.log(f'[{__addonid__}] token refresh formdata: {formdata}')
	j = requests.post(tokenUrl, headers=headers, data=formdata).json()
	lm4utils.log(f"[{__addonid__}] token refresh body: {json.dumps(j)}")

	if 'error' in j:
		lm4utils.log(f"[{__addonid__}] Could not fetch new access token. Refresh token likely expired.")
		lm4utils.displayMsg(lm4utils.getTranslation(30506), lm4utils.getTranslation(30509))
		return

	lm4utils.setSetting('access_token', j['access_token'])
	lm4utils.setSetting('refresh_token', j['refresh_token'])

def _plain(v):
	# v20 returns localized fields as {"value": "...", "language": "DE"}
	if isinstance(v, dict):
		v = v.get('value', '')
	if v is None:
		return ''
	return v if isinstance(v, str) else str(v)

def _getString(d,k):
	if not isinstance(d, dict):
		return ''
	# v20 format: plain key ("title", "synopsis", "name"), possibly a value object
	if k in d and d.get(k) is not None:
		return _plain(d.get(k))
	# old format: language specific keys (germanTitle, englishTitle, ...)
	try:
		s = d.get(lang[k], '')
		if s:
			return _plain(s)
		return _plain(d.get(english[k], ''))
	except Exception:
		return ''

def _getName(participant):
	if 'firstName' in participant['person']:
		return f"{participant['person']['firstName']} {participant['person']['lastName']}"
	else:
		return participant['person']['lastName']

def _getArt(item):
	thumb = ''
	fanart = ''
	poster = ''
	banner = ''
	if 'artworkUris' in item:
		for art in item['artworkUris']:
			if art['kind'] == 'Thumbnail' and thumb == '':
				thumb = art['resolution2x']
			elif art['kind'] == 'Thumbnail' and fanart == '':
				fanart = art['resolution4x']
			elif art['kind'] == 'Background':
				fanart = art['resolution1080']
			elif art['kind'] == 'CoverPortrait' and poster == '':
				poster = art['resolution4x']
			elif art['kind'] == 'Teaser' and banner == '':
				banner = art['resolution720']
	else:
		for art in item['artworks']:
			if art['kind'] == 'Thumbnail' and thumb == '':
				thumb = art['uri']['thumbnail2x']
			elif art['kind'] == 'Thumbnail' and fanart == '':
				fanart = art['uri']['resolution4x']
			elif art['kind'] == 'Background':
				fanart = art['uri']['resolution1080']
			elif art['kind'] == 'CoverPortrait' and poster == '':
				poster = art['uri']['thumbnail4x']
			elif art['kind'] == 'Teaser' and banner == '':
				banner = art['uri']['resolution720']
	return {'thumb':thumb, 'fanart':fanart, 'poster':poster, 'banner':banner}
