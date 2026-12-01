<!--/*******************************************************************
  *  _____   _   _____       ___   _____   _____   _____
  * |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  * | |_| | | | | |        / /| | | |___  | |___  | | | |
  * |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  * | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  * |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  *
  * Copyright (c) 2024 Picasso Robot Technology Co., Ltd.
  * All rights reserved.
  * @author shun
  * @brief  图标 img 封装
*******************************************************************/-->

<script setup>
defineProps({
    src: {
        type: String,
        required: true,
    },
    size: {
        type: Number,
        default: 18,
    },
    alt: {
        type: String,
        default: '',
    },
})
</script>

<template>
    <img
        :src="src"
        :width="size"
        :height="size"
        class="cassie_icon"
        :alt="alt"
    >
</template>

<style scoped>
.cassie_icon
{
    display: block;
    object-fit: contain;
    flex-shrink: 0;
    image-rendering: auto;
}
</style>
