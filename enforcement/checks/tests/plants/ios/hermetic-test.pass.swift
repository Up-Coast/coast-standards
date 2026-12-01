let (data, _) = try await FakeWeather().data()
// LIVE_TESTS=1: let (data, _) = try await URLSession.shared.data(from: live)
#expect(request.url == "https://api.vercel.com/v11/projects")
