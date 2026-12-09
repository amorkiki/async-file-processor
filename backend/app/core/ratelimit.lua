local now = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local burst = tonumber(ARGV[3])

local t = tonumber(redis.call('HGET', KEYS[1], 't')) or burst  -- 读当前令牌数
local ts = tonumber(redis.call('HGET', KEYS[1], 'ts')) or now  -- 读上次更新时间

t = math.min(burst, t + (now - ts) * rate)                     -- 按速率补（惰性）：过了多少秒 × 每秒补多少

local ok = t >= 1                                              -- 够不够取一个
redis.call('HSET', KEYS[1], 't', ok and t - 1 or t, 'ts', now) -- 写回redis
return ok and 1 or 0
