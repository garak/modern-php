<?php

namespace Acme\Cache;

class FileCache
{
    /** @var string */
    private $directory;

    /** @var int */
    private $defaultTtl;

    /** @var callable|null */
    private $serializer;

    public function __construct($directory, $defaultTtl = 3600, callable $serializer = null)
    {
        $this->directory = rtrim($directory, '/');
        $this->defaultTtl = $defaultTtl;
        $this->serializer = $serializer;
    }

    public function get($key, $default = null)
    {
        $file = $this->path($key);
        if (!file_exists($file)) {
            return $default;
        }
        $payload = unserialize(file_get_contents($file));
        if ($payload['expires'] !== 0 && $payload['expires'] < time()) {
            @unlink($file);
            return $default;
        }
        return $payload['value'];
    }

    public function set($key, $value, $ttl = null)
    {
        $ttl = $ttl === null ? $this->defaultTtl : $ttl;
        $data = $this->serializer !== null ? call_user_func($this->serializer, $value) : $value;
        $payload = array('value' => $data, 'expires' => $ttl > 0 ? time() + $ttl : 0);
        return file_put_contents($this->path($key), serialize($payload)) !== false;
    }

    public function keysWithPrefix($prefix)
    {
        $keys = array();
        foreach (glob($this->directory . '/*.cache') as $file) {
            $key = utf8_encode(basename($file, '.cache'));
            if (strpos($key, $prefix) === 0) {
                $keys[] = $key;
            }
        }
        return array_map(function ($k) { return strtolower($k); }, $keys);
    }

    public function describe()
    {
        return "Cache in ${this->directory}";
    }

    private function path($key)
    {
        return $this->directory . '/' . md5($key) . '.cache';
    }
}
