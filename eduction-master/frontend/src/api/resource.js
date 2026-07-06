import request from './request'

export const getRecommendations = () => request.get('/resources/recommend')
export const getResourceList = (params) => request.get('/resources/list', { params })
export const collectResource = (id) => request.post(`/resources/collect/${id}`)
export const getCollectedResources = () => request.get('/resources/collected')
