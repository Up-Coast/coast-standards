const res = await fakeWeather.now();
expect(request.url).toBe('https://api.vercel.com/v11/projects');
